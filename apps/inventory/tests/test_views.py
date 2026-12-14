import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.inventory.models import ChangeKind, Equipment, EquipmentChangeRequest, MovementKind

from .factories import EquipmentFactory, category, stock, unit

pytestmark = pytest.mark.django_db


@pytest.fixture
def equipment(org):
    eq = EquipmentFactory(laboratory=org.lab_fis_1, name="Osciloscópio", location="Armário secreto")
    stock(eq, 5, org.admin)
    return eq


def form_data(org, **overrides):
    data = {
        "laboratory": org.lab_fis_1.pk,
        "code": "FIS-200",
        "name": "Gerador de funções",
        "category": category("DURABLE").pk,
        "unit": unit("un").pk,
        "initial_quantity": "2",
        "location": "Bancada 1",
    }
    data.update(overrides)
    return data


class TestList:
    def test_public_list_without_location(self, client, equipment):
        content = client.get(reverse("inventory:list")).content.decode()
        assert "Osciloscópio" in content
        assert "Armário secreto" not in content
        assert "5 / 5" in content

    def test_lab_staff_sees_location_other_users_do_not(self, client, org, equipment):
        client.force_login(org.lab_assistant_fis_1)
        assert "Armário secreto" in client.get(reverse("inventory:list")).content.decode()
        client.force_login(org.course_director_physics)
        assert "Armário secreto" not in client.get(reverse("inventory:list")).content.decode()

    def test_filter_by_laboratory(self, client, org, equipment):
        EquipmentFactory(laboratory=org.lab_b, name="Balança")
        content = client.get(reverse("inventory:list"), {"lab": org.lab_b.pk}).content.decode()
        assert "Balança" in content and "Osciloscópio" not in content

    def test_low_stock_badge_for_staff(self, client, org):
        eq = EquipmentFactory(
            laboratory=org.lab_fis_1, category=category("CONSUMABLE"), unit=unit("L"), min_stock=1
        )
        stock(eq, "0.8", org.admin)
        client.force_login(org.professor_fis_1)
        assert "Estoque baixo" in client.get(reverse("inventory:list")).content.decode()


class TestDetail:
    def test_requires_login(self, client, equipment):
        response = client.get(reverse("inventory:detail", args=[equipment.pk]))
        assert response.status_code == 302

    def test_common_user_sees_details_but_not_location_or_history(self, client, org, equipment):
        client.force_login(org.common)
        content = client.get(reverse("inventory:detail", args=[equipment.pk])).content.decode()
        assert "Osciloscópio" in content
        assert "Armário secreto" not in content
        assert "Histórico de movimentações" not in content

    def test_staff_sees_location_and_history(self, client, org, equipment):
        client.force_login(org.professor_fis_1)
        content = client.get(reverse("inventory:detail", args=[equipment.pk])).content.decode()
        assert "Armário secreto" in content
        assert "Histórico de movimentações" in content


class TestCreateAndPending:
    def test_common_user_forbidden(self, client, org):
        client.force_login(org.common)
        assert client.get(reverse("inventory:create")).status_code == 403

    def test_professor_creates(self, client, org):
        client.force_login(org.professor_fis_1)
        response = client.post(reverse("inventory:create"), form_data(org))
        eq = Equipment.objects.get(code="FIS-200")
        assert response.url == reverse("inventory:detail", args=[eq.pk])
        assert eq.balances()["total"] == 2

    def test_professor_creates_with_photo(self, client, org, tmp_path):
        from io import BytesIO

        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (10, 10), "blue").save(buffer, "PNG")
        photo = SimpleUploadedFile("foto.png", buffer.getvalue(), content_type="image/png")
        client.force_login(org.professor_fis_1)
        client.post(reverse("inventory:create"), {**form_data(org), "photo": photo})
        assert Equipment.objects.get(code="FIS-200").photo

    def test_assistant_flow_until_approval(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        response = client.post(
            reverse("inventory:create"), form_data(org, justification="Chegou hoje")
        )
        assert response.url == reverse("inventory:pending_changes")
        change = EquipmentChangeRequest.objects.get(kind=ChangeKind.CREATE)

        client.force_login(org.professor_fis_1)
        content = client.get(reverse("inventory:pending_changes")).content.decode()
        assert "Gerador de funções" in content and "Chegou hoje" in content
        client.post(reverse("inventory:decide_change", args=[change.pk]), {"decision": "approve"})
        assert Equipment.objects.filter(code="FIS-200").exists()

    def test_other_professor_does_not_see_pending(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        client.post(reverse("inventory:create"), form_data(org))
        client.force_login(org.professor_b)
        content = client.get(reverse("inventory:pending_changes")).content.decode()
        assert "Gerador de funções" not in content


class TestActions:
    def test_edit(self, client, org, equipment):
        client.force_login(org.professor_fis_1)
        data = form_data(org, code=equipment.code, name="Osciloscópio digital")
        client.post(reverse("inventory:update", args=[equipment.pk]), data)
        equipment.refresh_from_db()
        assert equipment.name == "Osciloscópio digital"

    def test_stock_movement(self, client, org, equipment):
        client.force_login(org.professor_fis_1)
        client.post(
            reverse("inventory:stock", args=[equipment.pk]),
            {"kind": MovementKind.ADJUSTMENT_DECREASE, "quantity": "1", "note": "Perdido"},
        )
        assert equipment.balances()["total"] == 4

    def test_stock_error_is_shown(self, client, org, equipment):
        client.force_login(org.professor_fis_1)
        response = client.post(
            reverse("inventory:stock", args=[equipment.pk]),
            {"kind": MovementKind.ADJUSTMENT_DECREASE, "quantity": "9", "note": "x"},
        )
        assert "ficaria negativo" in response.content.decode()

    def test_write_off_page_forbidden_to_assistant(self, client, org, equipment):
        client.force_login(org.lab_assistant_fis_1)
        assert client.get(reverse("inventory:write_off", args=[equipment.pk])).status_code == 403

    def test_deactivate(self, client, org, equipment):
        client.force_login(org.professor_fis_1)
        client.post(reverse("inventory:deactivate", args=[equipment.pk]))
        equipment.refresh_from_db()
        assert not equipment.is_active
        assert equipment.code not in client.get(reverse("inventory:list")).content.decode()


class TestTransferViews:
    def test_request_and_decide(self, client, org, equipment):
        from apps.organization.models import Role
        from apps.organization.tests.factories import grant

        grant(org.professor_b, Role.LAB_PROFESSOR, org.lab_qui)
        client.force_login(org.professor_b)
        client.post(
            reverse("inventory:transfer_request", args=[equipment.pk]),
            {"destination": org.lab_qui.pk, "quantity": "2", "justification": "Aula"},
        )
        client.force_login(org.professor_fis_1)
        content = client.get(reverse("inventory:transfers")).content.decode()
        assert "Osciloscópio" in content
        from apps.inventory.models import TransferRequest

        transfer = TransferRequest.objects.get()
        client.post(
            reverse("inventory:decide_transfer", args=[transfer.pk]), {"decision": "approve"}
        )
        assert equipment.balances()["total"] == 3

    def test_transfer_page_forbidden_without_professor_role(self, client, org, equipment):
        client.force_login(org.lab_assistant_fis_1)
        response = client.get(reverse("inventory:transfer_request", args=[equipment.pk]))
        assert response.status_code == 403


class TestImportViews:
    def test_preview_then_confirm(self, client, org):
        client.force_login(org.professor_fis_1)
        file = SimpleUploadedFile(
            "inv.csv",
            "codigo;nome;categoria;unidade;quantidade\nFIS-9;Régua;Durável;un;3\n".encode(),
        )
        response = client.post(
            reverse("inventory:import"), {"laboratory": org.lab_fis_1.pk, "file": file}
        )
        assert "Confirmar importação" in response.content.decode()
        assert not Equipment.objects.filter(code="FIS-9").exists()
        client.post(reverse("inventory:import_confirm"))
        assert Equipment.objects.get(code="FIS-9").balances()["total"] == 3

    def test_preview_shows_errors_and_blocks_confirm(self, client, org):
        client.force_login(org.professor_fis_1)
        file = SimpleUploadedFile(
            "inv.csv", b"codigo;nome;categoria;unidade;quantidade\nFIS-9;Regua;Xyz;un;3\n"
        )
        response = client.post(
            reverse("inventory:import"), {"laboratory": org.lab_fis_1.pk, "file": file}
        )
        assert "tem erros" in response.content.decode()
        assert client.post(reverse("inventory:import_confirm")).url == reverse("inventory:import")

    def test_template_download(self, client):
        response = client.get(reverse("inventory:import_template"))
        assert response["Content-Type"].startswith("text/csv")
        assert "codigo;nome" in response.content.decode("utf-8-sig")

    def test_assistant_cannot_import(self, client, org):
        client.force_login(org.lab_assistant_fis_1)
        assert client.get(reverse("inventory:import")).status_code == 403


@pytest.mark.parametrize(
    "model",
    [
        "unitofmeasure",
        "equipmentcategory",
        "equipment",
        "stockmovement",
        "equipmentchangerequest",
        "transferrequest",
    ],
)
def test_admin_pages(client, org, model):
    client.force_login(org.admin)
    assert client.get(reverse(f"admin:inventory_{model}_changelist")).status_code == 200


@pytest.mark.parametrize(
    "name",
    ["create", "pending_changes", "transfers", "import", "update", "stock", "write_off", "detail"],
)
def test_pages_render_for_professor(client, org, equipment, name):
    client.force_login(org.professor_fis_1)
    args = [equipment.pk] if name in ("update", "stock", "write_off", "detail") else []
    assert client.get(reverse(f"inventory:{name}", args=args)).status_code == 200
