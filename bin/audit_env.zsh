#!/usr/bin/env zsh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 BACKFOREND LTDA
# Biblioteca de integracao com Docker Compose, LiteLLM e Postgres para auditorias Eklus.
# Zero dependencias de /tmp: todos os parametros vem de variaveis de ambiente
# populadas pelo bin/audit_runner.py a partir de config/env.json.

if [ -z "${AUDIT_WORKSPACE:-}" ]; then
  echo "ERRO: AUDIT_WORKSPACE nao definido. Exporte a variavel (ou defina \"workspace_dir\" em config/env.json)." >&2
  return 1
fi
: "${AUDIT_ENV_FILE:=$AUDIT_WORKSPACE/.env}"
: "${AUDIT_COMPOSE_FILE:=$AUDIT_WORKSPACE/docker-compose.yml}"
: "${AUDIT_COMPOSE_OVERRIDE:=}"
: "${AUDIT_COMPOSE_PROJECT:=}"
: "${AUDIT_APP_CONTAINER:=app-1}"
: "${AUDIT_LITELLM_CONTAINER:=litellm-1}"
: "${AUDIT_DB_CONTAINER:=db-1}"
: "${AUDIT_TOKEN_MODELS_FILE:=$AUDIT_WORKSPACE/.claude/session-env/litellm-token.models}"
: "${AUDIT_READY_TIMEOUT_S:=45}"

_audit_resolve_project() {
  if [ -n "$AUDIT_COMPOSE_PROJECT" ]; then
    printf '%s\n' "$AUDIT_COMPOSE_PROJECT"
    return 0
  fi
  docker inspect "$AUDIT_APP_CONTAINER" --format '{{index .Config.Labels "com.docker.compose.project"}}' 2>/dev/null
}

audit_set_models() {
  local pro="$1"
  local flash="$2"
  local deep="${3:-}"
  local proj
  local -a compose_args

  if [ ! -f "$AUDIT_ENV_FILE" ]; then
    echo "ERRO: arquivo .env nao encontrado em $AUDIT_ENV_FILE" >&2
    return 1
  fi
  if [ ! -f "$AUDIT_COMPOSE_FILE" ]; then
    echo "ERRO: docker-compose.yml nao encontrado em $AUDIT_COMPOSE_FILE" >&2
    return 1
  fi
  if [ -n "$AUDIT_COMPOSE_OVERRIDE" ] && [ ! -f "$AUDIT_COMPOSE_OVERRIDE" ]; then
    echo "ERRO: compose_override configurado ($AUDIT_COMPOSE_OVERRIDE), mas arquivo nao existe." >&2
    echo "Copie o override para config/local-override.yml ou defina \"compose_override\": \"\" em config/env.json." >&2
    return 1
  fi

  proj="$(_audit_resolve_project)"
  if [ -z "$proj" ]; then
    echo "ERRO: nao foi possivel determinar o projeto Docker Compose de $AUDIT_APP_CONTAINER." >&2
    return 1
  fi

  python3 - "$AUDIT_ENV_FILE" "$pro" "$flash" "$deep" <<'PY'
import os, re, shutil, sys, tempfile
path, pro, flash, deep = sys.argv[1:5]
updates = {
    "EKLUS_MODEL_PRO": pro,
    "EKLUS_MODEL_FLASH": flash,
    "EKLUS_MODEL_DEEP_CONTEXT": deep,
}
with open(path, encoding="utf-8") as f:
    lines = f.read().splitlines(keepends=True)
seen = set()
out = []
for line in lines:
    m = re.match(r'^([A-Z0-9_]+)=', line)
    if m and m.group(1) in updates:
        k = m.group(1)
        out.append(f"{k}={updates[k]}\n")
        seen.add(k)
    else:
        out.append(line)
if out and not out[-1].endswith("\n"):
    out[-1] += "\n"
for k, v in updates.items():
    if k not in seen:
        out.append(f"{k}={v}\n")

directory = os.path.dirname(os.path.abspath(path))
fd, tmp_path = tempfile.mkstemp(prefix=".env.audit.", dir=directory)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as tf:
        tf.writelines(out)
    shutil.copymode(path, tmp_path)
    os.replace(tmp_path, path)
except Exception:
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)
    raise
PY

  compose_args=(-p "$proj" -f "$AUDIT_COMPOSE_FILE")
  if [ -n "$AUDIT_COMPOSE_OVERRIDE" ]; then
    compose_args+=(-f "$AUDIT_COMPOSE_OVERRIDE")
  fi
  compose_args+=(--env-file "$AUDIT_ENV_FILE" up -d app)

  docker compose "${compose_args[@]}"

  # Aguarda container subir e o escopo da virtual key refletir o modelo PRO esperado.
  local waited=0 active_pro=""
  while [ "$waited" -lt "$AUDIT_READY_TIMEOUT_S" ]; do
    active_pro="$(docker exec "$AUDIT_APP_CONTAINER" sh -c 'printenv EKLUS_MODEL_PRO 2>/dev/null' 2>/dev/null || true)"
    if [ "$active_pro" = "$pro" ] && [ -f "$AUDIT_TOKEN_MODELS_FILE" ]; then
      break
    fi
    sleep 2
    waited=$((waited + 2))
  done

  echo "=== Imagem ativa ==="
  docker inspect "$AUDIT_APP_CONTAINER" --format '{{.Config.Image}}'
  echo "=== Env ativo (sem segredos) ==="
  docker exec "$AUDIT_APP_CONTAINER" sh -c 'for k in ANTHROPIC_MODEL EKLUS_MODEL_PRO EKLUS_MODEL_FLASH EKLUS_MODEL_DEEP_CONTEXT; do v=$(printenv "$k" 2>/dev/null); echo "$k=$v"; done'
  echo "=== Escopo da virtual key ==="
  if [ -f "$AUDIT_TOKEN_MODELS_FILE" ]; then
    cat "$AUDIT_TOKEN_MODELS_FILE"
    echo ""
  else
    echo "ATENCAO: $AUDIT_TOKEN_MODELS_FILE nao encontrado."
  fi
  if [ "$active_pro" != "$pro" ]; then
    echo "ATENCAO: apos ${waited}s, EKLUS_MODEL_PRO='$active_pro' (esperado '$pro')." >&2
    return 1
  fi
}

audit_capture_manifest() {
  local out_file="$1"
  {
    echo "data_utc=$(date -u '+%Y-%m-%d %H:%M:%S')"
    echo "target_branch=$(git -C "$AUDIT_WORKSPACE" branch --show-current 2>/dev/null || echo unknown)"
    echo "target_sha=$(git -C "$AUDIT_WORKSPACE" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "compose_override=${AUDIT_COMPOSE_OVERRIDE:-none}"
  } > "$out_file"
}

audit_export_db_ids() {
  local out_file="$1"
  docker exec -i "$AUDIT_DB_CONTAINER" sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -A -c "SELECT request_id FROM \"LiteLLM_SpendLogs\" ORDER BY \"startTime\" ASC;"' \
    > "$out_file"
}

audit_export_db_recent() {
  local out_csv="$1"
  local lookback_hours="${2:-24}"
  if [ "$lookback_hours" = "0" ]; then
    docker exec -i "$AUDIT_DB_CONTAINER" sh -c \
      'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" --csv' > "$out_csv" <<'SQL'
SELECT
  request_id,
  "startTime",
  "endTime",
  "completionStartTime",
  request_duration_ms,
  model,
  model_group,
  custom_llm_provider,
  status,
  prompt_tokens,
  completion_tokens,
  total_tokens,
  cache_hit,
  spend,
  (metadata::jsonb -> 'usage_object') AS usage_object,
  (metadata::jsonb -> 'hidden_params') AS hidden_params
FROM "LiteLLM_SpendLogs"
ORDER BY "startTime" ASC;
SQL
  else
    docker exec -i "$AUDIT_DB_CONTAINER" sh -c \
      'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" --csv -v h="$1"' \
      _ "$lookback_hours" > "$out_csv" <<'SQL'
SELECT
  request_id,
  "startTime",
  "endTime",
  "completionStartTime",
  request_duration_ms,
  model,
  model_group,
  custom_llm_provider,
  status,
  prompt_tokens,
  completion_tokens,
  total_tokens,
  cache_hit,
  spend,
  (metadata::jsonb -> 'usage_object') AS usage_object,
  (metadata::jsonb -> 'hidden_params') AS hidden_params
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= ((NOW() AT TIME ZONE 'UTC') - (:'h'::int * INTERVAL '1 hour'))
ORDER BY "startTime" ASC;
SQL
  fi
}

audit_export_db_range() {
  local first_start="$1"
  local last_end="$2"
  local out_csv="$3"
  docker exec -i "$AUDIT_DB_CONTAINER" sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" --csv -v s="$1" -v e="$2"' \
    _ "$first_start" "$last_end" > "$out_csv" <<'SQL'
SELECT
  request_id,
  "startTime",
  "endTime",
  "completionStartTime",
  request_duration_ms,
  model,
  model_group,
  custom_llm_provider,
  status,
  prompt_tokens,
  completion_tokens,
  total_tokens,
  cache_hit,
  spend,
  (metadata::jsonb -> 'usage_object') AS usage_object,
  (metadata::jsonb -> 'hidden_params') AS hidden_params
FROM "LiteLLM_SpendLogs"
WHERE "startTime" >= (:'s'::timestamp - INTERVAL '1 minute')
  AND "startTime" <= (:'e'::timestamp + INTERVAL '2 minutes')
ORDER BY "startTime" ASC;
SQL
}
