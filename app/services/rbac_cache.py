"""Cache em memoria Thread-Safe com TTL (Zero Dependencias Externas).

Projetado para Gunicorn com --worker-class gthread --workers 1 --threads 4
em containers de 512 MB de RAM (custo R$ 0, sem Redis):
- RBAC (Role -> frozenset de permissoes): lookup O(1) em ~50 ns.
- SystemConfig (chave -> valor): elimina queries repetidas em toda tela.
- UnreadCount (user_id -> contagem de notificacoes nao lidas): TTL curto (30s)
  com invalidacao explicita ao criar/ler notificacoes.
- Dashboard Aggregations (chave -> payload): TTL de 120s.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, FrozenSet, Generic, Hashable, Iterable, Optional, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


@dataclass(frozen=True)
class CacheStats:
    hits: int
    misses: int
    size: int
    maxsize: int
    ttl_seconds: float

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return (self.hits / total) if total else 0.0


class ThreadSafeTTLCache(Generic[K, V]):
    """Cache LRU + TTL em memoria protegido por RLock."""

    def __init__(self, maxsize: int = 256, ttl_seconds: float = 300.0) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize deve ser maior que zero")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds deve ser maior que zero")

        self._maxsize = maxsize
        self._ttl = float(ttl_seconds)
        self._lock = threading.RLock()
        self._store: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._hits = 0
        self._misses = 0

    def get(self, key: K) -> Optional[V]:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None

            expires_at, value = entry
            if now >= expires_at:
                del self._store[key]
                self._misses += 1
                return None

            self._store.move_to_end(key)
            self._hits += 1
            return value

    def set(self, key: K, value: V, ttl_override: Optional[float] = None) -> V:
        ttl = self._ttl if ttl_override is None else float(ttl_override)
        expires_at = time.monotonic() + ttl
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._maxsize:
                self._store.popitem(last=False)
            return value

    def get_or_load(self, key: K, loader: Callable[[], V]) -> V:
        """Retorna do cache ou carrega via loader() em caso de miss."""
        cached = self.get(key)
        if cached is not None:
            return cached

        loaded_value = loader()
        return self.set(key, loaded_value)

    def invalidate(self, key: K) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def stats(self) -> CacheStats:
        with self._lock:
            return CacheStats(
                hits=self._hits,
                misses=self._misses,
                size=len(self._store),
                maxsize=self._maxsize,
                ttl_seconds=self._ttl,
            )


class RBACPermissionCache:
    """Fachada especializada para permissoes RBAC, configuracoes e contadores."""

    def __init__(
        self,
        rbac_ttl: float = 300.0,
        config_ttl: float = 300.0,
        unread_ttl: float = 30.0,
        dashboard_ttl: float = 120.0,
    ) -> None:
        self._role_perms: ThreadSafeTTLCache[int, FrozenSet[str]] = ThreadSafeTTLCache(
            maxsize=64, ttl_seconds=rbac_ttl
        )
        self._sys_config: ThreadSafeTTLCache[str, dict[str, str]] = ThreadSafeTTLCache(
            maxsize=8, ttl_seconds=config_ttl
        )
        self._unread_counts: ThreadSafeTTLCache[int, int] = ThreadSafeTTLCache(
            maxsize=1024, ttl_seconds=unread_ttl
        )
        self._dashboard_data: ThreadSafeTTLCache[str, Any] = ThreadSafeTTLCache(
            maxsize=32, ttl_seconds=dashboard_ttl
        )

    # ---- RBAC (Role -> Permissions) ----

    def get_role_permissions(
        self,
        role_id: int,
        loader: Callable[[int], Iterable[str]],
    ) -> FrozenSet[str]:
        """Retorna frozenset imutavel com nomes de permissao do perfil."""
        return self._role_perms.get_or_load(
            role_id,
            lambda: frozenset(loader(role_id)),
        )

    def has_permission(
        self,
        role_id: Optional[int],
        permission_code: str,
        loader: Callable[[int], Iterable[str]],
    ) -> bool:
        if role_id is None:
            return False
        perms = self.get_role_permissions(role_id, loader)
        return "*" in perms or permission_code in perms

    def invalidate_role(self, role_id: int) -> None:
        self._role_perms.invalidate(role_id)

    def invalidate_all_roles(self) -> None:
        self._role_perms.clear()

    # ---- SystemConfig ----

    def get_system_configs(
        self, loader: Callable[[], dict[str, str]]
    ) -> dict[str, str]:
        return self._sys_config.get_or_load("all", loader)

    def invalidate_system_configs(self) -> None:
        self._sys_config.clear()

    # ---- Notificacoes Nao Lidas ----

    def get_unread_count(
        self, user_id: int, loader: Callable[[int], int]
    ) -> int:
        return self._unread_counts.get_or_load(
            user_id, lambda: int(loader(user_id))
        )

    def invalidate_unread(self, user_id: int) -> None:
        self._unread_counts.invalidate(user_id)

    def invalidate_all_unread(self) -> None:
        self._unread_counts.clear()

    # ---- Dashboard Aggregations ----

    def get_dashboard_payload(self, cache_key: str, loader: Callable[[], Any]) -> Any:
        return self._dashboard_data.get_or_load(cache_key, loader)

    def invalidate_dashboard(self, cache_key: Optional[str] = None) -> None:
        if cache_key is None:
            self._dashboard_data.clear()
        else:
            self._dashboard_data.invalidate(cache_key)

    def clear_all(self) -> None:
        """Limpa todos os caches em memoria (util ao recriar app em testes)."""
        self._role_perms.clear()
        self._sys_config.clear()
        self._unread_counts.clear()
        self._dashboard_data.clear()

    def snapshot_stats(self) -> dict[str, dict[str, Any]]:
        """Retorna estatisticas de hit-rate para diagnostico administrativo."""
        caches = {
            "rbac_roles": self._role_perms.stats(),
            "system_config": self._sys_config.stats(),
            "unread_counts": self._unread_counts.stats(),
            "dashboard": self._dashboard_data.stats(),
        }
        return {
            name: {
                "hits": st.hits,
                "misses": st.misses,
                "hit_rate_pct": round(st.hit_rate * 100, 2),
                "size": st.size,
                "maxsize": st.maxsize,
                "ttl_seconds": st.ttl_seconds,
            }
            for name, st in caches.items()
        }


# Singleton de processo (compartilhado entre todas as threads gthread)
rbac_cache = RBACPermissionCache()
