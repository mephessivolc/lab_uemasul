import factory

from apps.organization.models import Center, Course, Laboratory, Role, RoleAssignment


class CenterFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Center

    name = factory.Sequence(lambda n: f"Centro {n}")
    acronym = factory.Sequence(lambda n: f"C{n}")


class CourseFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Course

    center = factory.SubFactory(CenterFactory)
    name = factory.Sequence(lambda n: f"Curso {n}")


class LaboratoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Laboratory

    course = factory.SubFactory(CourseFactory)
    name = factory.Sequence(lambda n: f"Laboratório {n}")


def grant(user, role, scope=None):
    """Cria uma atribuição diretamente (sem política), para montar cenários de teste."""
    fields = {"center": None, "course": None, "laboratory": None}
    if isinstance(scope, Laboratory):
        fields["laboratory"] = scope
    elif isinstance(scope, Course):
        fields["course"] = scope
    elif isinstance(scope, Center):
        fields["center"] = scope
    return RoleAssignment.objects.create(user=user, role=Role(role), **fields)
