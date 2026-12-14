import pytest
from django.core.exceptions import ValidationError

from apps.accounts.validators import (
    format_cpf,
    format_phone,
    is_valid_cpf,
    mask_cpf,
    validate_cpf,
    validate_phone,
)

from .factories import generate_cpf


class TestCPF:
    @pytest.mark.parametrize("cpf", ["52998224725", "529.982.247-25", "111.444.777-35"])
    def test_accepts_valid_cpf_with_or_without_mask(self, cpf):
        assert is_valid_cpf(cpf)

    @pytest.mark.parametrize(
        "cpf",
        [
            "52998224724",  # dígito verificador errado
            "11111111111",  # todos os dígitos iguais
            "1234567890",  # dígitos a menos
            "",
            "abc",
        ],
    )
    def test_rejects_invalid_cpf(self, cpf):
        assert not is_valid_cpf(cpf)
        with pytest.raises(ValidationError):
            validate_cpf(cpf)

    def test_generated_cpfs_are_valid(self):
        assert all(is_valid_cpf(generate_cpf()) for _ in range(50))

    def test_format_and_mask(self):
        assert format_cpf("52998224725") == "529.982.247-25"
        assert mask_cpf("52998224725") == "***.982.247-**"


class TestPhone:
    @pytest.mark.parametrize("phone", ["99988887777", "(99) 98888-7777", "9933334444"])
    def test_accepts_valid_phone(self, phone):
        validate_phone(phone)

    @pytest.mark.parametrize("phone", ["988887777", "099988887777", ""])
    def test_rejects_invalid_phone(self, phone):
        with pytest.raises(ValidationError):
            validate_phone(phone)

    def test_format(self):
        assert format_phone("99988887777") == "(99) 98888-7777"
        assert format_phone("9933334444") == "(99) 3333-4444"
