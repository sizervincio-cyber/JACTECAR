"""Renova as licitações em segundo plano quando o sistema é aberto: quem abriu não espera a coleta."""
import json
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from painel import licitacoes

ESPERA = 3600  # segundos entre tentativas, para não insistir num portal fora do ar


class Atualizador:
    def __init__(self, arquivo, coletar=None, relogio=time.monotonic):
        self.arquivo, self.relogio = Path(arquivo), relogio
        self.coletar = coletar or licitacoes.coletar
        self._trava, self._tarefa, self._ultima = threading.Lock(), None, None

    def _em_dia(self):
        try:
            d = json.loads(self.arquivo.read_text(encoding="utf-8"))
            return d["coletado"] == date.today().isoformat() and not d["falhas"]
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _rodar(self):
        try:
            licitacoes.gravar(self.coletar((date.today() + timedelta(days=120)).isoformat()), self.arquivo)
        except (Exception, SystemExit) as e:  # a coleta nunca derruba o sistema
            print(f"licitações não atualizadas: {e}")

    def ao_abrir(self):
        """Dispara a coleta se o arquivo estiver velho. Devolve True enquanto houver coleta em curso."""
        with self._trava:
            if self._tarefa and self._tarefa.is_alive():
                return True
            if self._em_dia() or (self._ultima is not None and self.relogio() - self._ultima < ESPERA):
                return False
            self._ultima = self.relogio()
            self._tarefa = threading.Thread(target=self._rodar, name="licitacoes", daemon=True)
            self._tarefa.start()
            return True
