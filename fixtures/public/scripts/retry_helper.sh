#!/usr/bin/env bash
# retry_helper.sh — script exemplificar (ficticio) para exercicio de code review (C3p).
# Problemas propositais para encontrarmos: falta de flags rigidas, retry sem backoff,
# uso de path fixo em /tmp, variavel nao utilizada, ausencia de travamento (lock).

RETRIES=5
PATH_FIXO="/tmp/retry_helper.log"

log() {
  echo "$(date '+%F %T') $*" >> "$PATH_FIXO"
}

for i in $(seq 1 $RETRIES); do
  log "tentativa $i de $RETRIES"
  sleep 2
done

UNUSED_VAR="nao-usada-em-lugar-nenhum"
echo "ok" > /dev/null

# TODO: refatorar para funcao com exit codigos corretos
exit 0
