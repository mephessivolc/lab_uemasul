from django import template

register = template.Library()

COLORS = {
    "REQUESTED": "secondary",
    "VERIFIED": "info",
    "APPROVED": "primary",
    "READY": "warning",
    "CHECKED_OUT": "dark",
    "RETURNED": "success",
    "REJECTED": "danger",
    "EXPIRED": "secondary",
    "CANCELED": "secondary",
}


@register.inclusion_tag("loans/includes/status_badge.html")
def status_badge(lab_loan):
    return {
        "label": lab_loan.get_status_display(),
        "color": COLORS.get(lab_loan.status, "secondary"),
        "overdue": lab_loan.is_overdue,
    }
