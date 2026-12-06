"""Configuração e inventário do ambiente experimental da Issue #53."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import subprocess
from typing import Any

import psutil

RAIZ_PROJETO = Path(__file__).resolve().parents[2]
DIR_EVIDENCIAS_PADRAO = RAIZ_PROJETO / "docs" / "evidencias" / "issue53"


@dataclass(frozen=True)
class ConfiguracaoBenchmark:
    """Parâmetros explícitos e reproduzíveis para uma execução experimental."""

    run_id: str = "run-issue53"
    volumes: tuple[int, ...] = (50, 200, 500)
    repeticoes: int = 3
    amostras_http: int = 300
    aquecimento_http: int = 20
    concorrencia_http: int = 1
    concorrencia_http_paralela: int = 8
    particoes_kafka: int = 3
    kafka_bootstrap: str = "127.0.0.1:39092"
    es_url: str = "http://127.0.0.1:19200"
    redis_url: str = "redis://127.0.0.1:26379/0"
    redis_prefix: str = "enade_bench53"
    api_url: str = "http://127.0.0.1:18000"
    cache_ttl_segundos: int = 300
    cache_ttl_curto_segundos: int = 2
    timeout_http_segundos: float = 10.0
    output_dir: Path = field(default_factory=lambda: DIR_EVIDENCIAS_PADRAO)

    def para_dict_seguro(self) -> dict[str, Any]:
        """Serializa configuração garantindo ausência total de segredos ou tokens."""
        dados = asdict(self)
        dados["output_dir"] = str(self.output_dir)
        dados["volumes"] = list(self.volumes)
        return dados


def _executar_versao(cmd: list[str]) -> str:
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=10).strip()
    except Exception:
        return "indisponivel"


def coletar_inventario_ambiente(cfg: ConfiguracaoBenchmark) -> dict[str, Any]:
    """Coleta metadados objetivos de hardware, software e limites experimentais."""
    mem = psutil.virtual_memory()
    return {
        "data_utc": datetime.now(timezone.utc).isoformat(),
        "run_id": cfg.run_id,
        "sistema_operacional": platform.platform(),
        "arquitetura": platform.machine(),
        "cpus_logicas": os.cpu_count(),
        "memoria_total_gb": round(mem.total / (1024**3), 2),
        "memoria_disponivel_gb": round(mem.available / (1024**3), 2),
        "python_versao": platform.python_version(),
        "docker_versao": _executar_versao(
            ["docker", "version", "--format", "Client {{.Client.Version}} / Server {{.Server.Version}}"]
        ),
        "servicos_experimentais": {
            "kafka_imagem": "apache/kafka:3.9.1",
            "kafka_limites": {"cpus": 2.0, "memoria": "1024m", "particoes": cfg.particoes_kafka},
            "elasticsearch_imagem": "docker.elastic.co/elasticsearch/elasticsearch:8.15.3",
            "elasticsearch_limites": {"cpus": 2.0, "memoria": "1536m", "jvm_heap": "512m"},
            "redis_imagem": "redis:7.4-alpine",
            "redis_limites": {"cpus": 1.0, "memoria": "384m", "maxmemory": "256mb"},
            "fastapi_autenticacao": "JWT HS256 emitido via OpenLDAP LDAPS real (enade-openldap) com RBAC ativo",
            "pilha_kafka_es_modo": "infraestrutura de desenvolvimento isolada (docker-compose.bench53.yml, sem TLS/GSSAPI no broker/ES para testes controlados sem interferir nos volumes persistentes)",
        },
        "parametros_execucao": cfg.para_dict_seguro(),
    }
