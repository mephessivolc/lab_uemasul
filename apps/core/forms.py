from django import forms


def apply_bootstrap_classes(fields) -> None:
    """Aplica as classes do Bootstrap 5 aos widgets dos campos informados."""
    for field in fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            css = "form-check-input"
        elif isinstance(widget, forms.Select):
            css = "form-select"
        else:
            css = "form-control"
        current = widget.attrs.get("class", "")
        if css not in current.split():
            widget.attrs["class"] = f"{current} {css}".strip()


class BootstrapFormMixin:
    """Aplica as classes do Bootstrap 5 aos campos, mantendo o layout do sistema."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_bootstrap_classes(self.fields)
