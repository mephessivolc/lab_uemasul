"""Eventos de domínio.

As regras de negócio anunciam o que aconteceu ("pedido aprovado", "usuário
bloqueado") sem saber quem reage. A camada de notificações (e-mails) e a
auditoria se inscrevem nesses eventos. Os assinantes rodam depois que a
transação é confirmada no banco, para nunca avisar algo que foi desfeito.
"""

import logging
from collections import defaultdict
from collections.abc import Callable

from django.db import transaction

logger = logging.getLogger(__name__)

_subscribers: dict[str, list[Callable]] = defaultdict(list)


def subscribe(event: str, handler: Callable) -> None:
    if handler not in _subscribers[event]:
        _subscribers[event].append(handler)


def publish(event: str, **payload) -> None:
    def dispatch():
        for handler in list(_subscribers.get(event, [])):
            try:
                handler(event=event, **payload)
            except Exception:  # noqa: BLE001 - um assinante com falha não derruba os demais
                logger.exception("Falha ao processar o evento %s em %s", event, handler)

    transaction.on_commit(dispatch)


class capture:
    """Captura eventos publicados (uso em testes)::

    with events.capture() as captured:
        ...
    assert ("loan.approved", {...}) in captured
    """

    def __enter__(self):
        self.events = []
        self._original = publish

        def recorder(event, **payload):
            self.events.append((event, payload))

        globals()["publish"] = recorder
        return self.events

    def __exit__(self, *exc):
        globals()["publish"] = self._original
        return False
