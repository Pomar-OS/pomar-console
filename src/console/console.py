#!/usr/bin/env python3
"""Console: as mensagens do sistema e os relatórios de falhas, no estilo do Console do macOS (Sequoia).

- Barra lateral: Dispositivos (este computador: mensagens ao vivo do journal) e Relatórios (Relatórios de Falhas =
  systemd-coredump, Relatórios de Diagnóstico = /var/crash do apport, Diário do Sistema = journal por inicialização,
  Logs do Sistema = /var/log legíveis, Logs do Usuário = ~/.local/share/…log…).
- Iniciar/Pausar o streaming (`journalctl -f -o json`), Agora (volta ao fim), Limpar, Erros e Falhas.
- Busca com fichas como a do Mac: processo:kwin mensagem:"falhou" subsistema:sddm pid:123 tipo:erro;
  um "-" na frente nega (-processo:kwin). Enter transforma o texto em ficha; ⌫ no campo vazio apaga a última.
- Leve: buffer limitado (20 mil linhas), a tela é atualizada no máximo 4 vezes por segundo e só com as linhas novas.
Testes: CONSOLE_JOURNALCTL e CONSOLE_COREDUMPCTL trocam os comandos; CONSOLE_RAIZ prefixa /var (fixtures).
"""
import glob
import grp
import gzip
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import deque

from PyQt5.QtCore import QAbstractTableModel, QEvent, QModelIndex, QPointF, QProcess, QRectF, QSize, QTimer, Qt, \
    pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QPainterPath, QPalette, QPen,
                         QPixmap, QTextCharFormat, QTextCursor)
from PyQt5.QtWidgets import (QAbstractItemView, QAction, QApplication, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QSplitter,
                             QStackedWidget, QStyle, QStyledItemDelegate, QTableView, QTextEdit, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

try:
    import marca
except ImportError:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comum'))
    try:
        import marca
    except ImportError:
        marca = None

__version__ = '1.0.0'
AZUL = QColor(10, 132, 255)
VERMELHO = QColor(255, 69, 58)
AMARELO = QColor(255, 204, 0)
SERVIDOR = f'macbook-console-{os.getuid()}'
MAX_LINHAS = 20000
FOLGA = 2000                     # remove em blocos: menos resets do modelo
INTERVALO_TELA = 250             # ms entre atualizações da tabela
MONO = "'SF Mono', Menlo, 'DejaVu Sans Mono', monospace"


def titulo_app():
    return marca.nome('console', 'Console') if marca else 'Console'


def raiz():
    return os.environ.get('CONSOLE_RAIZ', '')


def cam(p):
    r = raiz()
    return r + p if r and p.startswith(('/var', '/run', '/etc')) else p


def comando(nome, padrao):
    """Comando trocável nos testes (CONSOLE_JOURNALCTL='python3 falso.py')."""
    v = os.environ.get('CONSOLE_' + nome.upper())
    return shlex.split(v) if v else [padrao]


# ================================================================ mensagens
# prioridade do syslog → tipo do Mac
TIPOS = {0: 'Falha', 1: 'Falha', 2: 'Falha', 3: 'Erro', 4: 'Padrão', 5: 'Padrão', 6: 'Info', 7: 'Depuração'}
TIPO_CHAVES = {'falha': {0, 1, 2}, 'fault': {0, 1, 2}, 'erro': {3}, 'error': {3}, 'padrão': {4, 5}, 'padrao': {4, 5},
               'default': {4, 5}, 'aviso': {4}, 'info': {6}, 'depuração': {7}, 'depuracao': {7}, 'debug': {7}}


def texto_campo(v):
    """O journal manda MESSAGE como texto, como lista de bytes (binário) ou ausente."""
    if v is None:
        return ''
    if isinstance(v, list):
        try:
            return bytes(x & 0xFF for x in v if isinstance(x, int)).decode('utf-8', 'replace')
        except (TypeError, ValueError):
            return ''
    return str(v)


def mensagem_de_json(linha):
    """Uma linha do `journalctl -o json` → dict da mensagem, ou None."""
    try:
        d = json.loads(linha)
    except (ValueError, TypeError):
        return None
    if not isinstance(d, dict):
        return None
    try:
        us = int(d.get('__REALTIME_TIMESTAMP') or d.get('_SOURCE_REALTIME_TIMESTAMP') or 0)
    except ValueError:
        us = 0
    try:
        pri = int(d.get('PRIORITY', 6))
    except ValueError:
        pri = 6
    proc = texto_campo(d.get('SYSLOG_IDENTIFIER') or d.get('_COMM')) or ('kernel' if d.get('_TRANSPORT') == 'kernel'
                                                                         else '—')
    unidade = texto_campo(d.get('_SYSTEMD_UNIT') or d.get('_SYSTEMD_USER_UNIT') or d.get('UNIT') or '')
    return {'t': us / 1e6, 'pri': pri, 'proc': proc, 'pid': texto_campo(d.get('_PID') or d.get('SYSLOG_PID')),
            'msg': texto_campo(d.get('MESSAGE')).rstrip('\n'), 'sub': unidade,
            'cat': texto_campo(d.get('CODE_FUNC') or d.get('_TRANSPORT') or ''),
            'uid': texto_campo(d.get('_UID')), 'exe': texto_campo(d.get('_EXE')),
            'cmd': texto_campo(d.get('_CMDLINE'))}


def hora(t):
    """Como o Console: 16:21:07.123456."""
    if not t:
        return ''
    return time.strftime('%H:%M:%S', time.localtime(t)) + f'.{int(round((t % 1) * 1e6)) % 1000000:06d}'


def data_hora(t):
    return time.strftime('%d/%m/%Y ', time.localtime(t)) + hora(t) if t else ''


def linha_texto(m):
    """Uma mensagem como linha de texto (copiar/salvar)."""
    return f"{data_hora(m['t'])}  {TIPOS.get(m['pri'], 'Padrão'):<9} {m['proc']}[{m['pid']}]: {m['msg']}"


# ---------------------------------------------------------------- busca com fichas
CAMPOS = {'processo': 'proc', 'process': 'proc', 'mensagem': 'msg', 'message': 'msg', 'subsistema': 'sub',
          'subsystem': 'sub', 'categoria': 'cat', 'category': 'cat', 'pid': 'pid', 'tipo': 'tipo', 'type': 'tipo',
          'qualquer': 'qualquer', 'any': 'qualquer'}
NOME_CAMPO = {'proc': 'Processo', 'msg': 'Mensagem', 'sub': 'Subsistema', 'cat': 'Categoria', 'pid': 'PID',
              'tipo': 'Tipo', 'qualquer': 'Qualquer'}


def ficha_de(texto):
    """'processo:kwin' → ('proc', 'kwin', False); '-pid:12' → ('pid', '12', True); 'foo' → ('qualquer','foo',False)."""
    t = texto.strip()
    neg = t[:1] in ('-', '!', '−') and len(t) > 1
    if neg:
        t = t[1:]
    campo, sep, valor = t.partition(':')
    if sep and campo.lower() in CAMPOS and valor:
        return (CAMPOS[campo.lower()], valor.strip('"\''), neg)
    return ('qualquer', t.strip('"\''), neg)


def dividir_busca(texto):
    """Texto livre → lista de fichas (respeita aspas: mensagem:"não encontrado")."""
    try:
        partes = shlex.split(texto)
    except ValueError:
        partes = texto.split()
    return [ficha_de(p) for p in partes if p.strip()]


def aceita(m, fichas, so_erros=False):
    if so_erros and m['pri'] > 3:
        return False
    for campo, valor, neg in fichas:
        v = valor.lower()
        if campo == 'tipo':
            ok = m['pri'] in TIPO_CHAVES.get(v, set())
        elif campo == 'pid':
            ok = m['pid'] == valor
        elif campo == 'qualquer':
            ok = v in m['msg'].lower() or v in m['proc'].lower() or v in m['sub'].lower() or v == m['pid']
        else:
            ok = v in (m.get(campo) or '').lower()
        if ok == neg:
            return False
    return True


# ================================================================ relatórios
def coredumps():
    """`coredumpctl list --json=short` → lista; None se o systemd-coredump não estiver instalado."""
    cmd = comando('coredumpctl', 'coredumpctl')
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd + ['list', '--json=short', '--no-pager', '-q'], capture_output=True, text=True,
                           timeout=8)
        dados = json.loads(r.stdout or '[]')
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    lst = []
    for d in dados if isinstance(dados, list) else []:
        exe = d.get('exe') or ''
        lst.append({'titulo': os.path.basename(exe) or str(d.get('pid')), 't': (d.get('time') or 0) / 1e6,
                    'pid': d.get('pid'), 'tipo': 'coredump', 'id': str(d.get('pid'))})
    lst.sort(key=lambda x: -x['t'])
    return lst


def info_coredump(pid):
    try:
        r = subprocess.run(comando('coredumpctl', 'coredumpctl') + ['info', str(pid), '--no-pager'],
                           capture_output=True, text=True, timeout=15, errors='replace')
        return r.stdout or r.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)


def campos_apport(p, limite=200000):
    """Cabeçalho de um .crash do apport (sem os blocos em base64)."""
    d = {}
    try:
        with open(cam(p), 'r', errors='replace') as f:
            lidos = 0
            for linha in f:
                lidos += len(linha)
                if lidos > limite:
                    break
                if not linha.startswith(' ') and ':' in linha:
                    k, _, v = linha.partition(':')
                    d[k] = v.strip()
    except OSError:
        pass
    return d


def texto_apport(p, limite=400000):
    """O .crash legível: os campos binários (CoreDump, base64) viram uma linha só."""
    saida, pular, total = [], False, 0
    try:
        with open(cam(p), 'r', errors='replace') as f:
            for linha in f:
                if not linha.startswith(' '):
                    k = linha.partition(':')[0]
                    pular = 'base64' in linha[:60] or k == 'CoreDump'
                    saida.append(f'{k}: (dados binários omitidos)' if pular else linha.rstrip('\n'))
                elif not pular:
                    saida.append(linha.rstrip('\n'))
                total += len(saida[-1]) if saida else 0
                if total > limite:
                    saida.append('…')
                    break
    except OSError as e:
        return str(e)
    return '\n'.join(saida)


def apport():
    lst = []
    for p in sorted(glob.glob(cam('/var/crash/*.crash'))):
        rel = p[len(raiz()):] if raiz() else p
        if not os.access(p, os.R_OK):
            continue
        c = campos_apport(rel)
        try:
            t = os.path.getmtime(p)
        except OSError:
            t = 0
        nome = os.path.basename(c.get('ExecutablePath', '')) or os.path.basename(p).split('.')[0].split('_')[-1]
        lst.append({'titulo': nome, 't': t, 'tipo': 'apport', 'caminho': rel, 'id': rel})
    lst.sort(key=lambda x: -x['t'])
    return lst


def ve_todo_o_journal():
    """Sem root nem os grupos adm/systemd-journal, o journalctl só mostra as mensagens do próprio usuário."""
    if os.getuid() == 0:
        return True
    try:
        nomes = {grp.getgrgid(g).gr_name for g in os.getgroups()}
    except KeyError:
        nomes = set()
    return bool(nomes & {'adm', 'systemd-journal', 'wheel'})


def legivel(p):
    return os.path.isfile(p) and os.access(p, os.R_OK)


def logs_sistema():
    lst = []
    for p in sorted(glob.glob(cam('/var/log/*')) + glob.glob(cam('/var/log/*/*'))):
        rel = p[len(raiz()):] if raiz() else p
        b = os.path.basename(p)
        if b in ('wtmp', 'btmp', 'lastlog', 'faillog') or '/journal' in rel or not legivel(p):
            continue
        lst.append({'titulo': rel.replace('/var/log/', ''), 't': os.path.getmtime(p), 'tipo': 'arquivo',
                    'caminho': rel, 'id': rel})
    return lst


def logs_usuario():
    casa = os.path.expanduser('~')
    padroes = [casa + '/.xsession-errors', casa + '/.local/share/*log*', casa + '/.local/share/*/*log*',
               casa + '/.local/share/*/*/*log*', casa + '/.cache/*log*']
    vistos, lst = set(), []
    for pad in padroes:
        for p in glob.glob(pad):
            if p in vistos or not legivel(p) or os.path.getsize(p) == 0:
                continue
            if not re.search(r'(\.log|\.txt|errors|log)(\.\d+)?(\.gz|\.old)?$', p, re.I):
                continue
            vistos.add(p)
            lst.append({'titulo': p.replace(casa + '/', '~/'), 't': os.path.getmtime(p), 'tipo': 'arquivo',
                        'caminho': p, 'id': p})
    lst.sort(key=lambda x: -x['t'])
    return lst


def ler_cauda(p, limite=1 << 20):
    try:
        if p.endswith('.gz'):
            with gzip.open(cam(p), 'rb') as f:
                dados = f.read()[-limite:]
        else:
            with open(cam(p), 'rb') as f:
                f.seek(0, 2)
                tam = f.tell()
                f.seek(max(0, tam - limite))
                dados = f.read()
                if tam > limite:
                    dados = dados.partition(b'\n')[2]
        if b'\x00' in dados[:4096]:
            return '(arquivo binário)'
        return dados.decode('utf-8', 'replace')
    except (OSError, EOFError) as e:
        return str(e)


# ================================================================ modelo da tabela
class ModeloMensagens(QAbstractTableModel):
    """Buffer limitado + lista dos índices visíveis. Só as linhas novas entram na vista (beginInsertRows)."""
    COLUNAS = [('tipo', ''), ('hora', 'Hora'), ('proc', 'Processo'), ('pid', 'PID'), ('sub', 'Subsistema'),
               ('cat', 'Categoria'), ('msg', 'Mensagem')]

    def __init__(self, maximo=MAX_LINHAS):
        super().__init__()
        self.maximo = maximo
        self.todas = []                # mensagens (em ordem de chegada)
        self.vis = []                  # posições absolutas em todas (base + i)
        self.base = 0
        self.fichas = []
        self.so_erros = False

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.vis)

    def columnCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.COLUNAS)

    def headerData(self, s, o, r=Qt.DisplayRole):
        if o == Qt.Horizontal and r == Qt.DisplayRole:
            return self.COLUNAS[s][1]
        return None

    def msg(self, linha):
        return self.todas[self.vis[linha] - self.base]

    def data(self, ind, r=Qt.DisplayRole):
        if not ind.isValid() or ind.row() >= len(self.vis):
            return None
        m = self.msg(ind.row())
        k = self.COLUNAS[ind.column()][0]
        if r == Qt.DisplayRole:
            if k == 'tipo':
                return ''
            if k == 'hora':
                return hora(m['t'])
            if k == 'msg':
                return m['msg'].strip().replace('\n', ' ⏎ ')[:600]
            return m.get(k, '')
        if r == Qt.ToolTipRole and k == 'tipo':
            return TIPOS.get(m['pri'])
        if r == Qt.UserRole:
            return m
        return None

    def adicionar(self, novas):
        """Acrescenta (descartando as mais antigas acima do limite) e devolve quantas ficaram visíveis."""
        if not novas:
            return 0
        if len(self.todas) + len(novas) > self.maximo + FOLGA:
            self.beginResetModel()
            self.todas.extend(novas)
            corte = len(self.todas) - self.maximo
            self.todas = self.todas[corte:]
            self.base += corte
            self._refiltrar()
            self.endResetModel()
            return len(self.vis)
        ini = self.base + len(self.todas)
        self.todas.extend(novas)
        novos_vis = [ini + i for i, m in enumerate(novas) if aceita(m, self.fichas, self.so_erros)]
        if novos_vis:
            n = len(self.vis)
            self.beginInsertRows(QModelIndex(), n, n + len(novos_vis) - 1)
            self.vis.extend(novos_vis)
            self.endInsertRows()
        return len(novos_vis)

    def _refiltrar(self):
        f, e, b = self.fichas, self.so_erros, self.base
        self.vis = [b + i for i, m in enumerate(self.todas) if aceita(m, f, e)]

    def filtrar(self, fichas=None, so_erros=None):
        if fichas is not None:
            self.fichas = fichas
        if so_erros is not None:
            self.so_erros = so_erros
        self.beginResetModel()
        self._refiltrar()
        self.endResetModel()

    def limpar(self):
        self.beginResetModel()
        self.base += len(self.todas)
        self.todas, self.vis = [], []
        self.endResetModel()


# ================================================================ aparência
_TEMA = [0.0, None]


def tema_escuro():
    agora = time.monotonic()
    if _TEMA[1] is None or agora - _TEMA[0] > 2:
        forcado = os.environ.get('POMAR_TEMA')         # capturas: claro/escuro sem mexer na sessão
        try:
            if forcado in ('claro', 'escuro'):
                raise LookupError(forcado)
            with open(os.path.expanduser('~/.config/macbook-aparencia')) as f:
                v = f.read().strip() == 'escuro'
        except LookupError:
            v = forcado == 'escuro'
        except OSError:
            v = QApplication.palette().color(QPalette.Window).lightness() < 128
        _TEMA[:] = [agora, v]
    return _TEMA[1]


def cores():
    if tema_escuro():
        return {'fundo': QColor(30, 30, 32), 'lateral': QColor(42, 42, 45), 'barra': QColor(50, 50, 53),
                'texto': QColor(236, 236, 240), 'sub': QColor(152, 152, 157), 'linha': QColor(255, 255, 255, 24),
                'sel': QColor(255, 255, 255, 34), 'zebra': QColor(255, 255, 255, 9), 'campo': QColor(255, 255, 255, 20),
                'ficha': QColor(10, 132, 255, 80), 'borda': QColor(0, 0, 0, 130), 'botao_on': QColor(255, 255, 255, 40)}
    return {'fundo': QColor(255, 255, 255), 'lateral': QColor(236, 236, 239), 'barra': QColor(246, 246, 248),
            'texto': QColor(28, 28, 30), 'sub': QColor(110, 110, 115), 'linha': QColor(0, 0, 0, 26),
            'sel': QColor(0, 0, 0, 26), 'zebra': QColor(0, 0, 0, 10), 'campo': QColor(0, 0, 0, 13),
            'ficha': QColor(10, 132, 255, 45), 'borda': QColor(0, 0, 0, 40), 'botao_on': QColor(0, 0, 0, 20)}


def css(c):
    return f'rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})'


def simbolo(nome, cor, tam=18):
    px = QPixmap(tam * 2, tam * 2)
    px.setDevicePixelRatio(2)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(tam / 24, tam / 24)
    p.setPen(QPen(cor, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if nome == 'iniciar':
        cam_ = QPainterPath()
        cam_.moveTo(8, 5)
        cam_.lineTo(19, 12)
        cam_.lineTo(8, 19)
        cam_.closeSubpath()
        p.setBrush(cor)
        p.drawPath(cam_)
    elif nome == 'pausar':
        p.setBrush(cor)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(6.5, 5, 4, 14), 1, 1)
        p.drawRoundedRect(QRectF(13.5, 5, 4, 14), 1, 1)
    elif nome == 'agora':
        p.drawLine(QPointF(12, 4), QPointF(12, 16))
        p.drawPolyline(QPointF(7, 11.5), QPointF(12, 16.5), QPointF(17, 11.5))
        p.drawLine(QPointF(6, 20), QPointF(18, 20))
    elif nome == 'limpar':
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawLine(QPointF(8.5, 15.5), QPointF(15.5, 8.5))
    elif nome == 'recarregar':
        p.drawArc(QRectF(5, 5, 14, 14), 60 * 16, 290 * 16)
        p.drawPolyline(QPointF(14.5, 3.2), QPointF(16.8, 6.3), QPointF(13.4, 7.8))
    elif nome == 'info':
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawLine(QPointF(12, 11), QPointF(12, 16.5))
        p.setBrush(cor)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 7.8), 1.2, 1.2)
    elif nome == 'compartilhar':
        p.drawPolyline(QPointF(9, 9), QPointF(6, 9), QPointF(6, 20), QPointF(18, 20), QPointF(18, 9), QPointF(15, 9))
        p.drawLine(QPointF(12, 3), QPointF(12, 14))
        p.drawPolyline(QPointF(8.5, 6.5), QPointF(12, 3), QPointF(15.5, 6.5))
    elif nome == 'lateral':
        p.drawRoundedRect(QRectF(3, 5, 18, 14), 3, 3)
        p.drawLine(QPointF(9, 5), QPointF(9, 19))
    elif nome == 'lupa':
        p.drawEllipse(QRectF(4, 4, 12, 12))
        p.drawLine(QPointF(14.5, 14.5), QPointF(20, 20))
    elif nome == 'computador':
        p.drawRoundedRect(QRectF(4, 5, 16, 11), 1.5, 1.5)
        p.drawLine(QPointF(2, 19), QPointF(22, 19))
    elif nome == 'relatorio':
        p.drawPolyline(QPointF(14, 3.5), QPointF(6, 3.5), QPointF(6, 20.5), QPointF(18, 20.5), QPointF(18, 7.5),
                       QPointF(14, 3.5), QPointF(14, 7.5), QPointF(18, 7.5))
        p.drawLine(QPointF(9, 12), QPointF(15, 12))
        p.drawLine(QPointF(9, 15.5), QPointF(15, 15.5))
    elif nome == 'raio':
        p.drawPolyline(QPointF(13, 3), QPointF(7, 13), QPointF(12, 13), QPointF(10, 21), QPointF(17, 10),
                       QPointF(12, 10), QPointF(13, 3))
    elif nome == 'diario':
        p.drawRoundedRect(QRectF(5, 3.5, 14, 17), 2, 2)
        for y in (8, 12, 16):
            p.drawLine(QPointF(8.5, y), QPointF(15.5, y))
    elif nome == 'pasta':
        p.drawPolyline(QPointF(3, 18.5), QPointF(3, 6), QPointF(9, 6), QPointF(11, 8), QPointF(21, 8),
                       QPointF(21, 18.5), QPointF(3, 18.5))
    elif nome == 'x':
        p.drawLine(QPointF(8, 8), QPointF(16, 16))
        p.drawLine(QPointF(16, 8), QPointF(8, 16))
    p.end()
    return px


class Botao(QWidget):
    """Botão de barra do Mac: símbolo em cima, rótulo pequeno embaixo."""
    clicado = pyqtSignal()

    def __init__(self, nome, rotulo, dica=''):
        super().__init__()
        self.nome, self.rotulo = nome, rotulo
        self.sobre = self.ativo = False
        f = QFont(self.font())
        f.setPixelSize(10)
        self.f = f
        self.setFixedSize(max(46, QFontMetrics(f).horizontalAdvance(rotulo) + 14), 46)
        self.setToolTip(dica or rotulo)

    def enterEvent(self, e):
        self.sobre = True
        self.update()

    def leaveEvent(self, e):
        self.sobre = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        if not self.isEnabled():
            p.setOpacity(0.35)
        r = QRectF((self.width() - 36) / 2, 3, 36, 26 if self.rotulo else 28)
        if self.ativo or (self.sobre and self.isEnabled()):
            cam_ = QPainterPath()
            cam_.addRoundedRect(r, 6, 6)
            p.fillPath(cam_, c['botao_on'] if self.ativo else c['campo'])
        cor = AZUL if self.ativo else (c['texto'] if tema_escuro() else QColor(70, 70, 76))
        p.drawPixmap(int(r.center().x() - 9), int(r.center().y() - 9), simbolo(self.nome, cor, 18))
        if self.rotulo:
            p.setFont(self.f)
            p.setPen(c['sub'])
            p.drawText(QRectF(0, 31, self.width(), 13), Qt.AlignCenter, self.rotulo)

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()) and self.isEnabled():
            self.clicado.emit()


class Ficha(QWidget):
    """Uma ficha da busca ("Processo: kwin"); clique troca o campo, × remove."""
    remover = pyqtSignal(object)
    mudar = pyqtSignal(object, str)

    def __init__(self, campo, valor, neg):
        super().__init__()
        self.campo, self.valor, self.neg = campo, valor, neg
        f = QFont(self.font())
        f.setPixelSize(11)
        self.f = f
        self.setFixedHeight(20)
        self.ajustar()
        self.setCursor(Qt.PointingHandCursor)

    def rotulo(self):
        return f"{NOME_CAMPO[self.campo]}{' ≠' if self.neg else ':'} {self.valor}"

    def ajustar(self):
        self.setFixedWidth(min(200, QFontMetrics(self.f).horizontalAdvance(self.rotulo()) + 30))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        cam_ = QPainterPath()
        cam_.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        p.fillPath(cam_, c['ficha'])
        p.setFont(self.f)
        p.setPen(c['texto'])
        fm = QFontMetrics(self.f)
        p.drawText(QRectF(8, 0, self.width() - 26, self.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self.rotulo(), Qt.ElideRight, self.width() - 26))
        p.drawPixmap(self.width() - 17, 4, simbolo('x', c['sub'], 12))

    def mouseReleaseEvent(self, e):
        if e.pos().x() > self.width() - 20:
            self.remover.emit(self)
            return
        m = QMenu(self)
        for k in ('qualquer', 'proc', 'msg', 'sub', 'cat', 'pid', 'tipo'):
            a = m.addAction(NOME_CAMPO[k])
            a.setCheckable(True)
            a.setChecked(k == self.campo)
            a.triggered.connect(lambda _=0, k=k: self.mudar.emit(self, k))
        m.addSeparator()
        a = m.addAction('Não Contém')
        a.setCheckable(True)
        a.setChecked(self.neg)
        a.triggered.connect(lambda _=0: self.mudar.emit(self, '!'))
        m.exec_(self.mapToGlobal(self.rect().bottomLeft()))


class CampoBusca(QWidget):
    """Campo de busca com fichas, como o do Console."""
    mudou = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.fichas = []
        h = QHBoxLayout(self)
        h.setContentsMargins(28, 4, 4, 4)            # a lupa é pintada no paintEvent
        h.setSpacing(4)
        self.h = h
        self.edit = QLineEdit()
        self.edit.setObjectName('buscaedit')
        self.edit.setPlaceholderText('Buscar')
        self.edit.setFrame(False)
        self.edit.setClearButtonEnabled(True)
        self.edit.textChanged.connect(lambda _: self.mudou.emit())
        self.edit.returnPressed.connect(self.virar_ficha)
        self.edit.installEventFilter(self)
        h.addWidget(self.edit, 1)
        self.setFixedHeight(30)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cam_ = QPainterPath()
        cam_.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 1.5, -0.5, -1.5), 7, 7)
        p.fillPath(cam_, cores()['campo'])
        if getattr(self, '_lupa', None) is None:      # o cursor piscando repinta o campo: sem refazer o desenho
            self._lupa = simbolo('lupa', cores()['sub'], 14)
        p.drawPixmap(9, (self.height() - 14) // 2, self._lupa)

    def estilo(self):
        self._lupa = None
        self.update()
        for f in self.fichas:
            f.update()

    def eventFilter(self, o, e):
        if o is self.edit and e.type() == QEvent.KeyPress:
            if e.key() == Qt.Key_Backspace and not self.edit.text() and self.fichas:
                self.tirar(self.fichas[-1])
                return True
            if e.key() == Qt.Key_Escape:
                self.edit.clear() if self.edit.text() else self.limpar()
                return True
        return super().eventFilter(o, e)

    def virar_ficha(self):
        fichas = dividir_busca(self.edit.text())
        self.edit.blockSignals(True)
        self.edit.clear()
        self.edit.blockSignals(False)
        for campo, valor, neg in fichas:
            self.por(campo, valor, neg, avisar=False)
        self.mudou.emit()

    def por(self, campo, valor, neg=False, avisar=True):
        f = Ficha(campo, valor, neg)
        f.remover.connect(self.tirar)
        f.mudar.connect(self._mudar)
        self.fichas.append(f)
        self.h.insertWidget(self.h.count() - 1, f)
        if avisar:
            self.mudou.emit()
        return f

    def _mudar(self, f, campo):
        if campo == '!':
            f.neg = not f.neg
        else:
            f.campo = campo
        f.ajustar()
        self.mudou.emit()

    def tirar(self, f):
        if f in self.fichas:
            self.fichas.remove(f)
            f.hide()
            f.deleteLater()
            self.mudou.emit()

    def limpar(self):
        for f in list(self.fichas):
            self.fichas.remove(f)
            f.hide()
            f.deleteLater()
        self.edit.clear()
        self.mudou.emit()

    def todas(self):
        return [(f.campo, f.valor, f.neg) for f in self.fichas] + dividir_busca(self.edit.text())


class Segmentos(QWidget):
    """Todas as Mensagens | Erros e Falhas."""
    mudou = pyqtSignal(int)

    def __init__(self, nomes):
        super().__init__()
        self.nomes, self.atual = nomes, 0
        f = QFont(self.font())
        f.setPixelSize(11)
        self.f = f
        fm = QFontMetrics(f)
        self.larg = [fm.horizontalAdvance(n) + 22 for n in nomes]
        self.setFixedSize(sum(self.larg) + 4, 22)

    def ret(self, i):
        return QRectF(2 + sum(self.larg[:i]), 2, self.larg[i], self.height() - 4)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        cam_ = QPainterPath()
        cam_.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        p.fillPath(cam_, c['campo'])
        for i, n in enumerate(self.nomes):
            r = self.ret(i)
            f = QFont(self.f)
            if i == self.atual:
                s = QPainterPath()
                s.addRoundedRect(r, 5, 5)
                if not tema_escuro():
                    p.fillPath(s.translated(0, 0.6), QColor(0, 0, 0, 30))
                p.fillPath(s, QColor(99, 99, 102) if tema_escuro() else QColor(255, 255, 255))
                f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.setPen(c['texto'])
            p.drawText(r, Qt.AlignCenter, n)

    def mousePressEvent(self, e):
        for i in range(len(self.nomes)):
            if self.ret(i).contains(QPointF(e.pos())):
                self.escolher(i)

    def escolher(self, i):
        if i != self.atual:
            self.atual = i
            self.update()
            self.mudou.emit(i)


class DelegadoTabela(QStyledItemDelegate):
    """Bolinha do tipo (vermelha = falha, amarela = erro) na primeira coluna."""

    def paint(self, p, op, ind):
        if ind.column() == 0:
            sel = op.state & QStyle.State_Selected
            if sel:
                p.fillRect(op.rect, AZUL)
            m = ind.data(Qt.UserRole)
            if m and m['pri'] <= 3:
                p.save()
                p.setRenderHint(QPainter.Antialiasing)
                p.setBrush(VERMELHO if m['pri'] <= 2 else AMARELO)
                p.setPen(QPen(QColor(255, 255, 255, 200), 1) if sel else Qt.NoPen)
                p.drawEllipse(QPointF(op.rect.center().x() + 1, op.rect.center().y() + 0.5), 4, 4)
                p.restore()
            return
        super().paint(p, op, ind)


class DelegadoLateral(QStyledItemDelegate):
    def sizeHint(self, op, ind):
        return QSize(op.rect.width(), 26 if ind.parent().isValid() else 30)

    def paint(self, p, op, ind):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        c = cores()
        vista = op.widget
        r = QRectF(op.rect)
        if not ind.parent().isValid():
            f = QFont(op.font)
            f.setPixelSize(11)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.setPen(c['sub'])
            p.drawText(QRectF(14, r.top() + 6, r.width(), r.height() - 6), Qt.AlignLeft | Qt.AlignVCenter, ind.data())
            p.restore()
            return
        sel = bool(op.state & QStyle.State_Selected)
        foco = vista is not None and vista.hasFocus()
        if sel:
            caixa = QRectF(8, r.top() + 1, vista.viewport().width() - 16, r.height() - 2)
            cam_ = QPainterPath()
            cam_.addRoundedRect(caixa, 6, 6)
            p.fillPath(cam_, AZUL if foco else c['sel'])
        branco = sel and foco
        p.drawPixmap(16, int(r.center().y() - 8),
                     simbolo(ind.data(Qt.UserRole + 1) or 'relatorio', QColor(255, 255, 255) if branco else AZUL, 16))
        f = QFont(op.font)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255) if branco else c['texto'])
        fm = QFontMetrics(f)
        n = ind.data(Qt.UserRole + 2)
        x = 40
        larg = (vista.viewport().width() if vista else r.right()) - x - 14 - (30 if n else 0)
        p.drawText(QRectF(x, r.top(), larg, r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(ind.data(), Qt.ElideRight, int(larg)))
        if n:
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 210) if branco else c['sub'])
            p.drawText(QRectF(x + larg, r.top(), 30, r.height()), Qt.AlignRight | Qt.AlignVCenter, str(n))
        p.restore()


class Faixa(QWidget):
    def __init__(self, chave='barra'):
        super().__init__()
        self.chave = chave

    def paintEvent(self, e):
        p = QPainter(self)
        c = cores()
        p.fillRect(self.rect(), c[self.chave])
        p.setPen(c['borda'] if tema_escuro() else c['linha'])
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


class Lateral(QTreeWidget):
    def paintEvent(self, e):
        p = QPainter(self.viewport())          # o Kvantum ignora o fundo da folha de estilo
        p.fillRect(self.viewport().rect(), cores()['lateral'])
        p.end()
        super().paintEvent(e)


# ================================================================ janela
FONTES = [('dispositivos', 'Dispositivos', None), ('este', None, 'computador'),
          ('relatorios', 'Relatórios', None), ('falhas', 'Relatórios de Falhas', 'raio'),
          ('diagnostico', 'Relatórios de Diagnóstico', 'relatorio'), ('diario', 'Diário do Sistema', 'diario'),
          ('logsis', 'Logs do Sistema', 'pasta'), ('logusu', 'Logs do Usuário', 'pasta')]


class Console(QMainWindow):
    def __init__(self, iniciar=False):
        super().__init__()
        self.modelo = ModeloMensagens()
        self.pendentes = deque()
        self.resto = b''
        self.proc = None
        self.seguir = True
        self.fonte = 'este'
        self.relatorios = []
        self._texto_bruto = ''
        self.setWindowTitle(titulo_app())
        self.resize(1080, 680)
        self.setMinimumSize(760, 440)
        self._montar()
        self._menus()
        self._estilo()
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVALO_TELA)
        self.timer.setSingleShot(True)             # só arma quando chegam linhas: parado não gasta CPU
        self.timer.timeout.connect(self.descarregar)
        self.escolher_fonte('este')
        self._botoes()
        self.lateral.setFocus()                    # e não o campo de busca (o cursor piscando gasta CPU)
        if iniciar:
            self.iniciar()

    # ---------- montagem
    def _montar(self):
        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        barra = Faixa('barra')
        barra.setFixedHeight(54)
        h = QHBoxLayout(barra)
        h.setContentsMargins(8, 2, 12, 2)
        h.setSpacing(0)
        self.b_lateral = Botao('lateral', '', 'Mostrar/Ocultar Barra Lateral')
        self.b_lateral.setFixedWidth(42)
        self.b_lateral.clicado.connect(self.alternar_lateral)
        h.addWidget(self.b_lateral)
        h.addSpacing(6)
        self.t_titulo = QLabel(titulo_app())
        self.t_titulo.setObjectName('titulo')
        h.addWidget(self.t_titulo)
        h.addStretch(1)
        self.b_iniciar = Botao('iniciar', 'Iniciar', 'Iniciar o streaming das mensagens')
        self.b_iniciar.clicado.connect(self.alternar)
        self.b_agora = Botao('agora', 'Agora', 'Rolar até a mensagem mais recente')
        self.b_agora.clicado.connect(self.agora)
        self.b_limpar = Botao('limpar', 'Limpar', 'Limpar as mensagens (⌘K)')
        self.b_limpar.clicado.connect(self.limpar)
        self.b_recarregar = Botao('recarregar', 'Recarregar', 'Recarregar (⌘R)')
        self.b_recarregar.clicado.connect(self.recarregar)
        self.b_info = Botao('info', 'Informações', 'Mostrar/Ocultar os detalhes (⌘I)')
        self.b_info.clicado.connect(self.alternar_detalhes)
        self.b_info.ativo = True
        self.b_compart = Botao('compartilhar', 'Compartilhar', 'Salvar as mensagens selecionadas')
        self.b_compart.clicado.connect(lambda: self.salvar(True))
        for b in (self.b_iniciar, self.b_agora, self.b_limpar, self.b_recarregar, self.b_info, self.b_compart):
            h.addWidget(b)
        h.addSpacing(10)
        self.busca = CampoBusca()
        self.busca.setFixedWidth(300)
        self.busca.mudou.connect(lambda: self._t_filtro.start())
        h.addWidget(self.busca)
        v.addWidget(barra)

        self.div = QSplitter(Qt.Horizontal)
        self.div.setHandleWidth(1)
        self.div.setChildrenCollapsible(False)
        self.lateral = Lateral()
        self.lateral.setObjectName('lateral')
        self.lateral.setHeaderHidden(True)
        self.lateral.setRootIsDecorated(False)
        self.lateral.setIndentation(0)
        self.lateral.setFrameShape(QFrame.NoFrame)
        self.lateral.setItemDelegate(DelegadoLateral(self.lateral))
        self.lateral.setMinimumWidth(200)
        self.lateral.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.itens_lat = {}
        pai = None
        for k, t, ic in FONTES:
            if ic is None:
                pai = QTreeWidgetItem([t])
                pai.setFlags(Qt.ItemIsEnabled)
                self.lateral.addTopLevelItem(pai)
            else:
                it = QTreeWidgetItem([t or self._nome_computador()])
                it.setData(0, Qt.UserRole, k)
                it.setData(0, Qt.UserRole + 1, ic)
                pai.addChild(it)
                self.itens_lat[k] = it
        self.lateral.expandAll()
        self.lateral.currentItemChanged.connect(
            lambda it, _: it is not None and it.data(0, Qt.UserRole) and self.escolher_fonte(it.data(0, Qt.UserRole)))
        self.div.addWidget(self.lateral)

        direita = QWidget()
        dv = QVBoxLayout(direita)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(0)
        filtro = Faixa('fundo')
        filtro.setFixedHeight(34)
        fh = QHBoxLayout(filtro)
        fh.setContentsMargins(10, 4, 12, 4)
        self.segmentos = Segmentos(['Todas as Mensagens', 'Erros e Falhas'])
        self.segmentos.mudou.connect(lambda i: self.definir_erros(i == 1))
        fh.addWidget(self.segmentos)
        self.t_fonte = QLabel('')
        self.t_fonte.setObjectName('fonte')
        fh.addWidget(self.t_fonte)
        fh.addStretch(1)
        self.t_estado = QLabel('')
        self.t_estado.setObjectName('estado')
        fh.addWidget(self.t_estado)
        dv.addWidget(filtro)

        self.paginas = QStackedWidget()
        self.div_v = QSplitter(Qt.Vertical)
        self.div_v.setHandleWidth(1)
        self.div_v.setChildrenCollapsible(False)
        pag0 = QWidget()
        p0 = QVBoxLayout(pag0)
        p0.setContentsMargins(0, 0, 0, 0)
        p0.setSpacing(0)
        self.vazio = QLabel()
        self.vazio.setObjectName('vazio')
        self.vazio.setAlignment(Qt.AlignCenter)
        self.vazio.setWordWrap(True)
        self.tabela = QTableView()
        self.tabela.setObjectName('tabela')
        self.tabela.setModel(self.modelo)
        self.tabela.setItemDelegate(DelegadoTabela(self.tabela))
        self.tabela.setShowGrid(False)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.setWordWrap(False)
        self.tabela.setFrameShape(QFrame.NoFrame)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabela.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.tabela.verticalHeader().hide()
        self.tabela.verticalHeader().setDefaultSectionSize(20)
        self.tabela.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        cab = self.tabela.horizontalHeader()
        cab.setHighlightSections(False)
        cab.setStretchLastSection(True)
        cab.setMinimumSectionSize(20)
        cab.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        for i, w in enumerate((24, 132, 150, 64, 170, 110)):
            cab.resizeSection(i, w)
        cab.setSectionResizeMode(0, QHeaderView.Fixed)
        cab.setContextMenuPolicy(Qt.CustomContextMenu)
        cab.customContextMenuRequested.connect(self._menu_colunas)
        for k in ('pid', 'sub', 'cat'):
            self.tabela.setColumnHidden(self._col(k), True)
        self.tabela.selectionModel().currentRowChanged.connect(lambda *_: self._detalhes())
        self.tabela.verticalScrollBar().valueChanged.connect(self._rolou)
        p0.addWidget(self.vazio, 1)
        p0.addWidget(self.tabela, 1)
        self.div_v.addWidget(pag0)
        self.detalhe = QTextEdit()
        self.detalhe.setObjectName('detalhe')
        self.detalhe.setReadOnly(True)
        self.detalhe.setFrameShape(QFrame.NoFrame)
        self.div_v.addWidget(self.detalhe)
        self.div_v.setSizes([430, 170])
        self.paginas.addWidget(self.div_v)
        self.div_r = QSplitter(Qt.Horizontal)
        self.div_r.setHandleWidth(1)
        self.div_r.setChildrenCollapsible(False)
        self.lista = QTreeWidget()
        self.lista.setObjectName('lista')
        self.lista.setHeaderLabels(['Nome', 'Data'])
        self.lista.setRootIsDecorated(False)
        self.lista.setFrameShape(QFrame.NoFrame)
        self.lista.setAlternatingRowColors(True)
        self.lista.setUniformRowHeights(True)
        self.lista.header().setStretchLastSection(False)
        self.lista.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.lista.header().resizeSection(1, 112)
        self.lista.setMinimumWidth(240)
        self.lista.currentItemChanged.connect(lambda *_: self._abrir_relatorio())
        self.div_r.addWidget(self.lista)
        self.texto = QPlainTextEdit()
        self.texto.setObjectName('texto')
        self.texto.setReadOnly(True)
        self.texto.setFrameShape(QFrame.NoFrame)
        self.texto.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.div_r.addWidget(self.texto)
        self.div_r.setSizes([300, 600])
        self.paginas.addWidget(self.div_r)
        dv.addWidget(self.paginas, 1)
        self.div.addWidget(direita)
        self.div.setSizes([220, 860])
        self.div.setStretchFactor(1, 1)
        v.addWidget(self.div, 1)
        self.setCentralWidget(central)
        self._t_filtro = QTimer(self)
        self._t_filtro.setSingleShot(True)
        self._t_filtro.setInterval(200)
        self._t_filtro.timeout.connect(self.aplicar_filtro)

    def _nome_computador(self):
        try:
            with open('/proc/sys/kernel/hostname') as f:
                return f.read().strip() or 'Este Computador'
        except OSError:
            return 'Este Computador'

    def _col(self, k):
        return [c[0] for c in ModeloMensagens.COLUNAS].index(k)

    def _menus(self):
        def acao(menu, nome, atalho, f, marcavel=False):
            a = QAction(nome, self)
            if atalho:
                a.setShortcuts([QKeySequence(x) for x in (atalho if isinstance(atalho, (list, tuple)) else [atalho])])
            a.setCheckable(marcavel)
            a.triggered.connect(f)
            menu.addAction(a)
            self.addAction(a)
            return a
        m = self.menuBar().addMenu('Arquivo')
        acao(m, 'Salvar…', 'Ctrl+S', lambda: self.salvar(False))
        acao(m, 'Salvar Seleção…', 'Ctrl+Shift+S', lambda: self.salvar(True))
        m.addSeparator()
        acao(m, 'Fechar', 'Ctrl+W', self.close)
        acao(m, f'Sair do {titulo_app()}', 'Ctrl+Q', self.close)
        m = self.menuBar().addMenu('Editar')
        acao(m, 'Copiar', ['Ctrl+C', 'Ctrl+Insert'], self.copiar)
        acao(m, 'Selecionar Tudo', 'Ctrl+A', self.selecionar_tudo)
        m.addSeparator()
        acao(m, 'Buscar', 'Ctrl+F', self.focar_busca)
        m = self.menuBar().addMenu('Visualizar')
        acao(m, 'Mostrar/Ocultar Barra Lateral', 'Ctrl+Alt+S', self.alternar_lateral)
        self.a_detalhes = acao(m, 'Mostrar Detalhes', 'Ctrl+I', self.alternar_detalhes, True)
        self.a_detalhes.setChecked(True)
        m.addSeparator()
        self.a_erros = acao(m, 'Somente Erros e Falhas', 'Ctrl+Shift+E',
                            lambda: self.segmentos.escolher(1 - self.segmentos.atual), True)
        sub = m.addMenu('Colunas')
        self.a_colunas = {}
        for k, t in ModeloMensagens.COLUNAS:
            if k in ('tipo', 'msg'):
                continue
            a = acao(sub, t, None, lambda v, k=k: self.tabela.setColumnHidden(self._col(k), not v), True)
            a.setChecked(not self.tabela.isColumnHidden(self._col(k)))
            self.a_colunas[k] = a
        m = self.menuBar().addMenu('Ação')
        self.a_iniciar = acao(m, 'Iniciar Streaming', 'Ctrl+Alt+R', self.alternar)
        acao(m, 'Agora', 'Ctrl+End', self.agora)
        acao(m, 'Limpar', 'Ctrl+K', self.limpar)
        acao(m, 'Recarregar', 'Ctrl+R', self.recarregar)
        m = self.menuBar().addMenu('Janela')
        acao(m, 'Minimizar', 'Ctrl+M', self.showMinimized)
        m = self.menuBar().addMenu('Ajuda')
        acao(m, f'Ajuda do {titulo_app()}', None, lambda: QMessageBox.information(
            self, titulo_app(), 'Clique em Iniciar para ver as mensagens do sistema ao vivo.\n\n'
            'Busca: digite e tecle Enter para criar uma ficha. Fichas: processo:, mensagem:, subsistema:, pid:, '
            'tipo: (erro, falha, info…). Um "-" na frente exclui: -processo:kwin.\n\n'
            '⌘K limpa, ⌘I mostra os detalhes, ⌘S salva.'))

    def _menu_colunas(self, pos):
        m = QMenu(self)
        for a in self.a_colunas.values():
            m.addAction(a)
        m.exec_(self.tabela.horizontalHeader().mapToGlobal(pos))

    def _estilo(self):
        _TEMA[1] = None
        c = cores()
        self.setStyleSheet(f"""
            QTreeWidget#lateral {{ background: {css(c['lateral'])}; border: none; outline: none; }}
            QTreeWidget#lateral::item:selected {{ background: transparent; }}
            QTableView#tabela, QTreeWidget#lista {{ background: {css(c['fundo'])};
                alternate-background-color: {css(c['zebra'])}; color: {css(c['texto'])}; border: none;
                selection-background-color: {css(AZUL)}; selection-color: white; font-size: 12px; outline: none; }}
            QTableView#tabela::item {{ padding: 0 4px; border: none; }}
            QTableView#tabela::item:selected, QTreeWidget#lista::item:selected {{ background: {css(AZUL)};
                color: white; }}
            QHeaderView::section {{ background: {css(c['fundo'])}; color: {css(c['sub'])}; border: none;
                border-bottom: 1px solid {css(c['linha'])}; border-right: 1px solid {css(c['linha'])};
                padding: 3px 6px; font-size: 11px; font-weight: 600; }}
            QTextEdit#detalhe {{ background: {css(c['fundo'])}; color: {css(c['texto'])}; border: none;
                border-top: 1px solid {css(c['linha'])}; }}
            QPlainTextEdit#texto {{ background: {css(c['fundo'])}; color: {css(c['texto'])}; border: none;
                border-left: 1px solid {css(c['linha'])}; font-family: {MONO}; font-size: 11px; }}
            QLineEdit#buscaedit {{ background: transparent; border: none; color: {css(c['texto'])};
                font-size: 13px; }}
            QLabel#titulo {{ color: {css(c['texto'])}; font-size: 15px; font-weight: 700; }}
            QLabel#estado, QLabel#fonte {{ color: {css(c['sub'])}; font-size: 11px; }}
            QLabel#fonte {{ font-size: 12px; font-weight: 600; color: {css(c['texto'])}; }}
            QLabel#vazio {{ background: {css(c['fundo'])}; color: {css(c['sub'])}; font-size: 14px;
                padding: 40px; }}
            QSplitter::handle {{ background: {css(c['borda'])}; }}
            QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {css(QColor(c['sub'].red(), c['sub'].green(), c['sub'].blue(), 110))}; border-radius: 3px; min-height: 30px;
                margin: 2px; }}
            QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
            QScrollBar::handle:horizontal {{ background: {css(QColor(c['sub'].red(), c['sub'].green(), c['sub'].blue(), 110))}; border-radius: 3px; min-width: 30px;
                margin: 2px; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
                background: transparent; border: none; width: 0; height: 0; }}
        """)
        self.busca.estilo()
        for w in self.findChildren(QWidget):
            if isinstance(w, (Botao, Segmentos, Faixa, Ficha)):
                w.update()
        self._detalhes()

    def changeEvent(self, e):
        if e.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange) and not getattr(self, '_estilando', 0):
            self._estilando = 1
            self._estilo()
            self._estilando = 0
        super().changeEvent(e)

    def alternar_lateral(self):
        self.lateral.setVisible(not self.lateral.isVisible())

    # ---------- fontes da barra lateral
    def escolher_fonte(self, k):
        it = self.itens_lat.get(k)
        if it is None:
            return
        if self.lateral.currentItem() is not it:
            self.lateral.setCurrentItem(it)       # volta aqui pelo sinal
            return
        self.fonte = k
        ao_vivo = k == 'este'
        self.paginas.setCurrentIndex(0 if ao_vivo else 1)
        self.segmentos.setVisible(ao_vivo)
        self.t_fonte.setVisible(not ao_vivo)
        self.t_fonte.setText('' if ao_vivo else it.text(0))
        if not ao_vivo:
            self.carregar_relatorios()
        self._botoes()

    def carregar_relatorios(self):
        k = self.fonte
        self.lista.clear()
        self._texto_bruto = ''
        self.texto.clear()
        lst = []
        if k == 'falhas':
            lst = coredumps()
            if lst is None:
                lst = []
                self._texto_bruto = ('O systemd-coredump não está instalado: as falhas dos apps ficam nos Relatórios '
                                     'de Diagnóstico (apport).')
        elif k == 'diagnostico':
            lst = apport()
        elif k == 'logsis':
            lst = logs_sistema()
        elif k == 'logusu':
            lst = logs_usuario()
        elif k == 'diario':
            agora = time.time()
            lst = [{'titulo': 'Inicialização atual', 't': agora, 'tipo': 'diario', 'id': '0'},
                   {'titulo': 'Erros desta inicialização', 't': agora, 'tipo': 'diario', 'id': 'erros'},
                   {'titulo': 'Kernel (desta inicialização)', 't': agora, 'tipo': 'diario', 'id': 'kernel'},
                   {'titulo': 'Inicialização anterior', 't': 0, 'tipo': 'diario', 'id': '-1'}]
        self.relatorios = lst
        for r in lst:
            w = QTreeWidgetItem([r['titulo'], time.strftime('%d/%m/%y %H:%M', time.localtime(r['t'])) if r['t']
                                 else ''])
            w.setData(0, Qt.UserRole, r)
            w.setToolTip(0, r.get('caminho') or r['titulo'])
            self.lista.addTopLevelItem(w)
        n = len(lst)
        self.itens_lat[k].setData(0, Qt.UserRole + 2, n or None)
        self.t_estado.setText(f'{n} {"item" if n == 1 else "itens"}')
        if n:
            self.lista.setCurrentItem(self.lista.topLevelItem(0))
        else:
            self._texto_bruto = self._texto_bruto or 'Nenhum relatório.'
            self._mostrar_texto()

    def conteudo_relatorio(self, r):
        if r['tipo'] == 'coredump':
            return info_coredump(r['pid'])
        if r['tipo'] == 'apport':
            return texto_apport(r['caminho'])
        if r['tipo'] == 'diario':
            args = {'0': ['-b', '0', '-n', '3000'], '-1': ['-b', '-1', '-n', '3000'],
                    'erros': ['-b', '0', '-p', '3', '-n', '3000'], 'kernel': ['-k', '-b', '0', '-n', '3000']}[r['id']]
            try:
                p = subprocess.run(comando('journalctl', 'journalctl') + args + ['--no-pager', '-q'],
                                   capture_output=True, text=True, timeout=20, errors='replace')
                return p.stdout or p.stderr or '(vazio)'
            except (OSError, subprocess.SubprocessError) as e:
                return str(e)
        return ler_cauda(r['caminho'])

    def _abrir_relatorio(self):
        it = self.lista.currentItem()
        if not it:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._texto_bruto = self.conteudo_relatorio(it.data(0, Qt.UserRole))
        finally:
            QApplication.restoreOverrideCursor()
        self._mostrar_texto()

    def _mostrar_texto(self):
        t = self._texto_bruto
        fichas = self.busca.todas()
        livres = [v.lower() for c, v, n in fichas if not n]
        negadas = [v.lower() for c, v, n in fichas if n]
        if livres or negadas:
            t = '\n'.join(l for l in t.splitlines() if all(v in l.lower() for v in livres) and
                          not any(v in l.lower() for v in negadas))
        self.texto.setPlainText(t)
        sels = []
        if livres:
            fmt = QTextCharFormat()
            fmt.setBackground(QColor(255, 214, 10, 170))
            fmt.setForeground(QColor(28, 28, 30))
            doc = self.texto.document()
            for v in livres[:3]:
                c = doc.find(v)
                while not c.isNull() and len(sels) < 2000:
                    s = QTextEdit.ExtraSelection()
                    s.cursor, s.format = c, fmt
                    sels.append(s)
                    c = doc.find(v, c)
        self.texto.setExtraSelections(sels)
        self.texto.moveCursor(QTextCursor.End if self.fonte in ('logsis', 'logusu', 'diario') else QTextCursor.Start)

    # ---------- streaming
    def alternar(self):
        self.pausar() if self.proc else self.iniciar()

    def iniciar(self):
        if self.proc:
            return
        if self.fonte != 'este':
            self.escolher_fonte('este')
        cmd = comando('journalctl', 'journalctl') + ['-f', '-o', 'json', '-n', '300', '--no-pager', '-q']
        if not shutil.which(cmd[0]):
            QMessageBox.warning(self, titulo_app(), 'O journalctl não foi encontrado.')
            return
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.SeparateChannels)
        self.proc.setStandardErrorFile(QProcess.nullDevice())
        self.proc.readyReadStandardOutput.connect(self._ler)
        self.proc.finished.connect(self._terminou)
        self.proc.start(cmd[0], cmd[1:])
        self.resto = b''
        self.seguir = True
        self._botoes()

    def pausar(self):
        p, self.proc = self.proc, None
        if p:
            try:
                p.finished.disconnect(self._terminou)
            except TypeError:
                pass
            p.terminate()
            if not p.waitForFinished(800):
                p.kill()
                p.waitForFinished(500)
        self.descarregar()
        self.timer.stop()
        self._botoes()

    def _terminou(self, *_):
        if self.proc:
            self._ler()
            self.proc = None
            self.descarregar()
            self.timer.stop()
            self._botoes()

    def _ler(self):
        if not self.proc:
            return
        dados = self.resto + bytes(self.proc.readAllStandardOutput())
        linhas = dados.split(b'\n')
        self.resto = linhas.pop()
        self.pendentes.extend(l for l in linhas if l)
        while len(self.pendentes) > MAX_LINHAS:        # rajada enorme: guarda só o fim
            self.pendentes.popleft()
        if self.pendentes and not self.timer.isActive():
            self.timer.start()

    def receber(self, linhas):
        """Para os testes: entrega linhas JSON como se viessem do journalctl."""
        self.pendentes.extend(l.encode() if isinstance(l, str) else l for l in linhas)

    def descarregar(self):
        if not self.pendentes:
            return
        novas = []
        while self.pendentes:
            m = mensagem_de_json(self.pendentes.popleft())
            if m:
                novas.append(m)
        self.modelo.adicionar(novas)
        self._vazio()
        if self.seguir and self.modelo.rowCount():
            self.tabela.scrollToBottom()
        self._contagem()

    def _rolou(self, v):
        self.seguir = v >= self.tabela.verticalScrollBar().maximum() - 4

    def agora(self):
        if self.fonte != 'este':
            self.escolher_fonte('este')
        self.seguir = True
        self.tabela.scrollToBottom()

    def limpar(self):
        if self.fonte != 'este':
            return
        self.pendentes.clear()
        self.modelo.limpar()
        self._detalhes()
        self._vazio()
        self._contagem()

    def recarregar(self):
        if self.fonte == 'este':
            self.pausar()
            self.modelo.limpar()
            self.iniciar()
        else:
            self.carregar_relatorios()

    def _botoes(self):
        vivo = bool(self.proc)
        self.b_iniciar.nome, self.b_iniciar.rotulo = ('pausar', 'Pausar') if vivo else ('iniciar', 'Iniciar')
        self.b_iniciar.update()
        self.a_iniciar.setText('Pausar Streaming' if vivo else 'Iniciar Streaming')
        este = self.fonte == 'este'
        for b in (self.b_agora, self.b_limpar, self.b_info):
            b.setEnabled(este)
        self._vazio()
        self._contagem()

    def _vazio(self):
        este = self.fonte == 'este'
        sem = self.modelo.rowCount() == 0
        if self.modelo.todas:
            self.vazio.setText('Nenhuma mensagem corresponde à busca.')
        elif self.proc:
            self.vazio.setText('Aguardando mensagens…')
        else:
            self.vazio.setText('Clique em Iniciar para começar a transmitir as mensagens de log deste computador.')
        self.vazio.setVisible(este and sem)
        self.tabela.setVisible(not sem)

    def _contagem(self):
        if self.fonte != 'este':
            return
        n, tot = self.modelo.rowCount(), len(self.modelo.todas)
        t = f'{n:,} mensage{"m" if n == 1 else "ns"}'.replace(',', '.')
        if n != tot:
            t += f' de {tot:,}'.replace(',', '.')
        if self.proc:
            t = 'Transmitindo · ' + t
        if not ve_todo_o_journal():
            t += ' · só deste usuário'
            self.t_estado.setToolTip('Sem os grupos adm ou systemd-journal, o sistema só mostra as mensagens deste '
                                     'usuário.')
        self.t_estado.setText(t if tot or self.proc else '')

    # ---------- filtro e detalhes
    def definir_erros(self, v):
        self.a_erros.setChecked(v)
        self.modelo.filtrar(so_erros=v)
        self._depois_filtro()

    def aplicar_filtro(self):
        if self.fonte == 'este':
            self.modelo.filtrar(fichas=self.busca.todas())
            self._depois_filtro()
        else:
            self._mostrar_texto()

    def _depois_filtro(self):
        self._vazio()
        self._contagem()
        if self.seguir:
            self.tabela.scrollToBottom()

    def alternar_detalhes(self):
        vis = self.detalhe.isHidden()
        self.detalhe.setVisible(vis)
        self.a_detalhes.setChecked(vis)
        self.b_info.ativo = vis
        self.b_info.update()

    def mensagem_atual(self):
        i = self.tabela.currentIndex()
        return self.modelo.msg(i.row()) if i.isValid() and i.row() < self.modelo.rowCount() else None

    def _detalhes(self):
        m = self.mensagem_atual()
        c = cores()
        if not m:
            self.detalhe.setHtml(f'<div style="color:{css(c["sub"])}; margin:16px; font-size:12px" align="center">'
                                 'Nenhuma mensagem selecionada</div>')
            return

        def esc(t):
            return str(t).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        tipo = TIPOS.get(m['pri'], 'Padrão')
        cor = {'Falha': css(VERMELHO), 'Erro': css(AMARELO) if tema_escuro() else '#b58900'}.get(tipo, css(c['sub']))
        campos = [('Hora', data_hora(m['t'])), ('Tipo', tipo), ('Processo', m['proc']), ('PID', m['pid'] or '—'),
                  ('Subsistema', m['sub'] or '—'), ('Categoria', m['cat'] or '—'), ('Usuário (UID)', m['uid'] or '—'),
                  ('Executável', m['exe'] or '—'), ('Comando', m['cmd'] or '—')]
        h = [f'<div style="margin:8px 12px; color:{css(c["texto"])}">',
             f'<pre style="font-family:{MONO}; font-size:12px; white-space:pre-wrap; margin:0 0 10px 0">'
             f'{esc(m["msg"])}</pre><table cellspacing="0" cellpadding="1" style="font-size:11px">']
        for k, v in campos:
            st = f'color:{cor}; font-weight:600' if k == 'Tipo' else ''
            h.append(f'<tr><td style="color:{css(c["sub"])}; padding-right:14px" nowrap>{k}</td>'
                     f'<td style="{st}">{esc(v)}</td></tr>')
        h.append('</table></div>')
        self.detalhe.setHtml(''.join(h))

    # ---------- copiar e salvar
    def linhas_selecionadas(self):
        linhas = sorted({i.row() for i in self.tabela.selectionModel().selectedRows()})
        return [linha_texto(self.modelo.msg(r)) for r in linhas if r < self.modelo.rowCount()]

    def copiar(self):
        w = QApplication.focusWidget()
        if isinstance(w, QLineEdit):
            w.copy()
            return
        if isinstance(w, (QPlainTextEdit, QTextEdit)) and w.textCursor().hasSelection():
            w.copy()
            return
        if self.fonte == 'este':
            t = self.linhas_selecionadas()
            if t:
                QApplication.clipboard().setText('\n'.join(t) + '\n')
        else:
            QApplication.clipboard().setText(self.texto.toPlainText())

    def selecionar_tudo(self):
        w = QApplication.focusWidget()
        if isinstance(w, QLineEdit):
            w.selectAll()
        elif self.fonte == 'este':
            self.tabela.selectAll()
        else:
            self.texto.selectAll()

    def texto_para_salvar(self, selecao):
        if self.fonte != 'este':
            sel = self.texto.textCursor().selectedText().replace('\u2029', '\n')
            return (sel if selecao and sel else self.texto.toPlainText()) + '\n'
        if selecao:
            t = self.linhas_selecionadas()
            if t:
                return '\n'.join(t) + '\n'
        return '\n'.join(linha_texto(self.modelo.msg(r)) for r in range(self.modelo.rowCount())) + '\n'

    def salvar(self, selecao=False, arq=None):
        if arq is None:
            pasta = os.path.expanduser('~/Documentos')
            nome = time.strftime('Console %Y-%m-%d %H.%M.%S.log')
            arq, _ = QFileDialog.getSaveFileName(self, 'Salvar Mensagens', os.path.join(
                pasta if os.path.isdir(pasta) else os.path.expanduser('~'), nome), 'Texto (*.log *.txt)')
            if not arq:
                return False
        try:
            with open(arq, 'w', encoding='utf-8') as f:
                f.write(self.texto_para_salvar(selecao))
        except OSError as e:
            QMessageBox.warning(self, titulo_app(), f'Não foi possível salvar.\n{e}')
            return False
        return True

    def focar_busca(self):
        self.busca.edit.setFocus()
        self.busca.edit.selectAll()

    def closeEvent(self, e):
        self.pausar()
        super().closeEvent(e)


def main():
    if '--version' in sys.argv:
        print(f'macbook-console {__version__}')
        return
    for k, v in (('XDG_CURRENT_DESKTOP', 'KDE'), ('KDE_FULL_SESSION', 'true'), ('KDE_SESSION_VERSION', '5')):
        os.environ.setdefault(k, v)
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    __import__('importlib.util').util.find_spec('macmenu') and __import__('macmenu').instalar(app)
    s = QLocalSocket()
    s.connectToServer(SERVIDOR)
    if s.waitForConnected(300):
        s.write(b'mostrar')
        s.flush()
        s.waitForBytesWritten(300)
        return
    app.setApplicationName(titulo_app())
    app.setDesktopFileName('macbook-console')
    app.setWindowIcon(QIcon.fromTheme('utilities-log-viewer', QIcon.fromTheme('utilities-terminal')))
    j = Console(iniciar='--iniciar' in sys.argv)
    if '--erros' in sys.argv:
        j.segmentos.escolher(1)
    if '--buscar' in sys.argv[:-1]:                # ex.: --buscar 'processo:sddm' (vira ficha, como o Enter)
        j.busca.edit.setText(sys.argv[sys.argv.index('--buscar') + 1])
        j.busca.virar_ficha()
    for k in ('falhas', 'diagnostico', 'diario', 'logsis', 'logusu'):
        if f'--{k}' in sys.argv:
            j.escolher_fonte(k)
    QLocalServer.removeServer(SERVIDOR)
    srv = QLocalServer()
    srv.listen(SERVIDOR)

    def frente():
        j.showNormal()
        j.raise_()
        j.activateWindow()

    def nova():
        con = srv.nextPendingConnection()
        con.readyRead.connect(lambda: (con.readAll(), frente()))
    srv.newConnection.connect(nova)
    j.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
