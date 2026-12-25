#!/usr/bin/env python3
"""Testes do Console, sem tela e sem journal real: journalctl e coredumpctl falsos, /var/crash e /var/log falsos.
Uso: python3 teste_console.py [caminho/do/console]     SO=trecho filtra os casos; DEPURAR=1 mostra o traceback.
Só encerra processos que o próprio teste criou (o journalctl falso)."""
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
BASE = Path(tempfile.mkdtemp(prefix='teste-console-'))
RAIZ, BIN, CASA = BASE / 'raiz', BASE / 'bin', BASE / 'casa'
os.environ.update(CONSOLE_RAIZ=str(RAIZ), HOME=str(CASA), XDG_CONFIG_HOME=str(CASA / '.config'), POMAR_TEMA='claro',
                  CONSOLE_JOURNALCTL=f'{sys.executable} {BIN / "journalctl"}',
                  CONSOLE_COREDUMPCTL=f'{sys.executable} {BIN / "coredumpctl"}',
                  POMAR_MARCA_DIR=str(BASE / 'marca'))
APP = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name('console.py'))
casos = []
T0 = 1798000000.25


def caso(f):
    casos.append(f)
    return f


def msg(i, proc='kwin_x11', pri=6, texto=None, unidade='plasma-kwin_x11.service', pid=None):
    return json.dumps({'__REALTIME_TIMESTAMP': str(int((T0 + i) * 1e6)), 'PRIORITY': str(pri),
                       'SYSLOG_IDENTIFIER': proc, '_PID': str(pid or 1000 + i), 'MESSAGE': texto or f'mensagem {i}',
                       '_SYSTEMD_UNIT': unidade, '_UID': '1000', '_COMM': proc})


def montar():
    BIN.mkdir(parents=True)
    linhas = [msg(1), msg(2, 'sddm', 3, 'Falha ao autenticar', 'sddm.service'),
              msg(3, 'kernel', 2, 'i915 0000:00:02.0: GPU HANG', ''),
              json.dumps({'__REALTIME_TIMESTAMP': str(int((T0 + 4) * 1e6)), 'PRIORITY': '6',
                          '_COMM': 'binario', 'MESSAGE': list(b'ol\xc3\xa1 bytes')})]
    (BIN / 'linhas.json').write_text('\n'.join(linhas) + '\n')
    (BIN / 'journalctl').write_text(f'''import sys, time
a = sys.argv[1:]
open({str(BASE / "args.txt")!r}, "a").write(" ".join(a) + "\\n")
if "-f" in a:
    sys.stdout.write(open({str(BIN / "linhas.json")!r}).read()); sys.stdout.flush()
    time.sleep(60)
elif "-p" in a:
    print("dez 24 10:00:00 mac sddm[1]: Falha ao autenticar")
else:
    print("dez 24 10:00:00 mac kernel: Linux version 6.8\\ndez 24 10:00:01 mac kwin_x11[2]: pronto")
''')
    (BIN / 'coredumpctl').write_text('''import sys, json
a = sys.argv[1:]
if a[0] == "list":
    print(json.dumps([{"time": 1798000000000000, "pid": 4242, "uid": 1000, "sig": 11, "corefile": "present",
                       "exe": "/usr/bin/plasmashell", "size": 1000}]))
else:
    print("           PID: 4242 (plasmashell)\\n        Signal: 11 (SEGV)\\n    Executable: /usr/bin/plasmashell")
''')
    crash = RAIZ / 'var/crash'
    crash.mkdir(parents=True)
    (crash / '_usr_bin_kwin_x11.1000.crash').write_text(
        'ProblemType: Crash\nDate: Wed Dec 24 10:00:00 2026\nExecutablePath: /usr/bin/kwin_x11\n'
        'CoreDump: base64\n H4sICAAAAAAC/0NvcmVEdW1wAA==\n AAAAAAAAAAAAAAAA\nStacktrace:\n #0  0x0 in abort ()\n')
    log = RAIZ / 'var/log'
    (log / 'apt').mkdir(parents=True)
    (log / 'syslog').write_text('\n'.join(f'linha {i} {"kwin erro" if i % 10 == 0 else "ok"}' for i in range(200)))
    (log / 'apt/history.log').write_text('Start-Date: 2026-12-24\n')
    (log / 'wtmp').write_bytes(b'\x00' * 100)
    (log / 'secreto.log').write_text('x')
    (log / 'secreto.log').chmod(0)
    (CASA / '.local/share/sddm').mkdir(parents=True)
    (CASA / '.local/share/sddm/xorg-session.log').write_text('sessão iniciada\n')
    (CASA / '.xsession-errors').write_text('aviso qualquer\n')
    (BASE / 'marca').mkdir()
    (BASE / 'marca/nomes').write_text('console=Console\n')


def main():
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtCore import QEvent, Qt
    from PyQt5.QtGui import QKeyEvent
    montar()
    app = QApplication(sys.argv)
    spec = spec_from_file_location('console', APP, loader=SourceFileLoader('console', str(APP)))
    C = module_from_spec(spec)
    spec.loader.exec_module(C)

    def esperar(cond, tempo=8):
        fim = time.monotonic() + tempo
        while time.monotonic() < fim:
            app.processEvents()
            if cond():
                return True
            time.sleep(0.02)
        return False

    @caso
    def mensagem_do_journal():
        m = C.mensagem_de_json(msg(2, 'sddm', 3, 'Falha ao autenticar', 'sddm.service'))
        assert m['proc'] == 'sddm' and m['pri'] == 3 and m['sub'] == 'sddm.service' and m['pid'] == '1002'
        assert C.TIPOS[m['pri']] == 'Erro' and C.hora(m['t']).endswith('.250000'), C.hora(m['t'])
        b = C.mensagem_de_json(json.dumps({'MESSAGE': list('olá'.encode()), '_COMM': 'x', 'PRIORITY': '1'}))
        assert b['msg'] == 'olá' and C.TIPOS[b['pri']] == 'Falha'
        assert C.mensagem_de_json('não é json') is None and C.mensagem_de_json('[1]') is None

    @caso
    def fichas_de_busca():
        assert C.dividir_busca('processo:kwin -pid:12 "falhou ao"') == [
            ('proc', 'kwin', False), ('pid', '12', True), ('qualquer', 'falhou ao', False)]
        assert C.dividir_busca('mensagem:"não encontrado" subsistema:sddm tipo:erro') == [
            ('msg', 'não encontrado', False), ('sub', 'sddm', False), ('tipo', 'erro', False)]
        assert C.dividir_busca('url:http://x') == [('qualquer', 'url:http://x', False)]
        m = C.mensagem_de_json(msg(2, 'sddm', 3, 'Falha ao autenticar', 'sddm.service'))
        assert C.aceita(m, [('proc', 'SDDM', False)]) and not C.aceita(m, [('proc', 'sddm', True)])
        assert C.aceita(m, [('tipo', 'erro', False)]) and not C.aceita(m, [('tipo', 'falha', False)])
        assert C.aceita(m, [('qualquer', 'autenticar', False), ('sub', 'sddm', False)])
        assert C.aceita(m, [], so_erros=True) and not C.aceita(C.mensagem_de_json(msg(1)), [], so_erros=True)

    @caso
    def streaming_iniciar_e_pausar():
        j = C.Console()
        assert j.vazio.isVisibleTo(j) and 'Iniciar' in j.vazio.text()
        j.iniciar()
        assert j.b_iniciar.rotulo == 'Pausar' and j.a_iniciar.text() == 'Pausar Streaming'
        assert esperar(lambda: j.modelo.rowCount() == 4), j.modelo.rowCount()
        args = (BASE / 'args.txt').read_text()
        assert '-f -o json' in args, args
        assert j.modelo.msg(3)['msg'] == 'olá bytes'
        assert 'Transmitindo' in j.t_estado.text() and '4 mensagens' in j.t_estado.text(), j.t_estado.text()
        p = j.proc
        j.pausar()
        assert j.proc is None and p.state() == 0, 'o journalctl continuou rodando'
        assert j.b_iniciar.rotulo == 'Iniciar' and j.modelo.rowCount() == 4
        j.close()

    @caso
    def erros_e_falhas_e_busca_na_tabela():
        j = C.Console()
        j.receber([msg(1), msg(2, 'sddm', 3, 'Falha ao autenticar', 'sddm.service'),
                   msg(3, 'kernel', 2, 'GPU HANG', ''), msg(4, 'kwin_x11', 6, 'janela aberta')])
        j.descarregar()
        assert j.modelo.rowCount() == 4
        j.segmentos.escolher(1)
        assert j.modelo.rowCount() == 2 and j.a_erros.isChecked()
        assert '2 mensagens de 4' in j.t_estado.text(), j.t_estado.text()
        j.segmentos.escolher(0)
        j.busca.edit.setText('processo:kwin')
        j.busca.virar_ficha()                       # Enter: o texto vira ficha
        assert [(f.campo, f.valor) for f in j.busca.fichas] == [('proc', 'kwin')] and not j.busca.edit.text()
        j.aplicar_filtro()
        assert j.modelo.rowCount() == 2
        j.busca.edit.setText('aberta')
        j.aplicar_filtro()
        assert j.modelo.rowCount() == 1 and j.modelo.msg(0)['msg'] == 'janela aberta'
        j.busca.edit.clear()
        f = j.busca.fichas[0]
        j.busca._mudar(f, '!')                       # "Não Contém"
        j.aplicar_filtro()
        assert j.modelo.rowCount() == 2 and f.rotulo() == 'Processo ≠ kwin'
        ev = QKeyEvent(QEvent.KeyPress, Qt.Key_Backspace, Qt.NoModifier)
        j.busca.eventFilter(j.busca.edit, ev)       # ⌫ no campo vazio apaga a ficha
        j.aplicar_filtro()
        assert not j.busca.fichas and j.modelo.rowCount() == 4
        j.busca.edit.setText('nada-disso')
        j.aplicar_filtro()
        assert j.modelo.rowCount() == 0 and j.vazio.isVisibleTo(j) and 'busca' in j.vazio.text()
        j.close()

    @caso
    def buffer_limitado():
        modelo = C.ModeloMensagens(maximo=1000)
        lote = [C.mensagem_de_json(msg(i)) for i in range(5000)]
        for k in range(0, 5000, 250):
            modelo.adicionar(lote[k:k + 250])
        assert len(modelo.todas) <= 1000 + C.FOLGA and modelo.rowCount() == len(modelo.todas)
        assert modelo.msg(modelo.rowCount() - 1)['msg'] == 'mensagem 4999'
        modelo.filtrar(fichas=[('qualquer', 'mensagem 49', False)])
        assert all('mensagem 49' in modelo.msg(i)['msg'] for i in range(modelo.rowCount()))
        assert C.MAX_LINHAS == 20000 and C.INTERVALO_TELA >= 200

    @caso
    def atualizacao_limitada_da_tela():
        j = C.Console()
        resets = []
        j.modelo.modelReset.connect(lambda: resets.append(1))
        inseridos = []
        j.modelo.rowsInserted.connect(lambda *a: inseridos.append(a[2] - a[1] + 1))
        j.receber([msg(i) for i in range(3000)])
        assert j.modelo.rowCount() == 0, 'a tabela mudou antes do temporizador'
        t = time.process_time()
        j.descarregar()
        custo = time.process_time() - t
        assert inseridos == [3000] and not resets, (inseridos, resets)
        assert custo < 1.5, f'3000 linhas custaram {custo:.2f} s de CPU'
        j.close()

    @caso
    def detalhes_copiar_e_salvar():
        j = C.Console()
        j.receber([msg(1, texto='primeira'), msg(2, 'sddm', 3, 'Falha ao autenticar', 'sddm.service')])
        j.descarregar()
        j.tabela.selectRow(1)
        j.tabela.setCurrentIndex(j.modelo.index(1, 1))
        t = j.detalhe.toPlainText()
        assert 'Falha ao autenticar' in t and 'sddm.service' in t and 'Erro' in t, t
        j.tabela.selectAll()
        j.tabela.setFocus()
        j.copiar()
        cb = QApplication.clipboard().text().splitlines()
        assert len(cb) == 2 and 'sddm[1002]: Falha ao autenticar' in cb[1] and 'Erro' in cb[1], cb
        j.tabela.clearSelection()
        j.tabela.selectRow(0)
        saida = BASE / 'sel.log'
        assert j.salvar(True, str(saida))
        assert saida.read_text().count('\n') == 1 and 'primeira' in saida.read_text()
        assert j.salvar(False, str(saida)) and saida.read_text().count('\n') == 2
        j.alternar_detalhes()
        assert j.detalhe.isHidden() and not j.a_detalhes.isChecked()
        j.limpar()
        assert j.modelo.rowCount() == 0 and not j.modelo.todas
        j.close()

    @caso
    def relatorios_de_falhas_e_diagnostico():
        j = C.Console()
        j.escolher_fonte('falhas')
        assert j.paginas.currentIndex() == 1 and j.lista.topLevelItemCount() == 1
        assert j.lista.topLevelItem(0).text(0) == 'plasmashell'
        assert 'SEGV' in j.texto.toPlainText()
        assert j.itens_lat['falhas'].data(0, Qt.UserRole + 2) == 1
        j.escolher_fonte('diagnostico')
        assert j.lista.topLevelItem(0).text(0) == 'kwin_x11'
        t = j.texto.toPlainText()
        assert 'ExecutablePath: /usr/bin/kwin_x11' in t and 'CoreDump: (dados binários omitidos)' in t, t
        assert 'H4sI' not in t and '#0  0x0 in abort' in t
        j.close()

    @caso
    def sem_systemd_coredump():
        antes = os.environ['CONSOLE_COREDUMPCTL']
        os.environ['CONSOLE_COREDUMPCTL'] = '/nao/existe/coredumpctl'
        try:
            j = C.Console()
            j.escolher_fonte('falhas')
            assert j.lista.topLevelItemCount() == 0 and 'systemd-coredump' in j.texto.toPlainText()
            j.close()
        finally:
            os.environ['CONSOLE_COREDUMPCTL'] = antes

    @caso
    def logs_do_sistema_e_do_usuario():
        j = C.Console()
        j.escolher_fonte('logsis')
        nomes = [j.lista.topLevelItem(i).text(0) for i in range(j.lista.topLevelItemCount())]
        assert 'syslog' in nomes and 'apt/history.log' in nomes, nomes
        assert 'wtmp' not in nomes and ('secreto.log' not in nomes or os.getuid() == 0), nomes
        i = nomes.index('syslog')
        j.lista.setCurrentItem(j.lista.topLevelItem(i))
        assert 'linha 199' in j.texto.toPlainText()
        j.busca.edit.setText('kwin')
        j.aplicar_filtro()
        linhas = j.texto.toPlainText().splitlines()
        assert len(linhas) == 20 and all('kwin' in l for l in linhas), len(linhas)
        assert j.texto.extraSelections(), 'sem destaque da busca'
        j.busca.limpar()
        j.aplicar_filtro()
        j.escolher_fonte('logusu')
        nomes = [j.lista.topLevelItem(i).text(0) for i in range(j.lista.topLevelItemCount())]
        assert '~/.local/share/sddm/xorg-session.log' in nomes and '~/.xsession-errors' in nomes, nomes
        j.escolher_fonte('diario')
        assert j.lista.topLevelItemCount() == 4 and 'Linux version' in j.texto.toPlainText()
        j.lista.setCurrentItem(j.lista.topLevelItem(1))
        assert 'Falha ao autenticar' in j.texto.toPlainText()
        j.agora()                                     # "Agora" volta às mensagens ao vivo
        assert j.fonte == 'este' and j.paginas.currentIndex() == 0
        j.close()

    @caso
    def tema_e_atalhos():
        j = C.Console()
        claro = j.styleSheet()
        os.environ['POMAR_TEMA'] = 'escuro'
        j._estilo()
        assert j.styleSheet() != claro and 'rgba(30,30,32,255)' in j.styleSheet()
        os.environ['POMAR_TEMA'] = 'claro'
        j._estilo()
        mapa = {a.text(): a.shortcut().toString() for a in j.actions()}
        assert mapa['Limpar'] == 'Ctrl+K' and mapa['Buscar'] == 'Ctrl+F' and mapa['Salvar…'] == 'Ctrl+S'
        assert mapa['Copiar'] == 'Ctrl+C' and mapa['Mostrar Detalhes'] == 'Ctrl+I'
        # o keyd entrega ⌘C como Ctrl+Insert (para valer também no terminal): Copiar atende os dois
        todos = {a.text(): [k.toString() for k in a.shortcuts()] for a in j.actions()}
        assert todos['Copiar'] == ['Ctrl+C', 'Ctrl+Ins'], todos['Copiar']
        assert j.windowTitle() == 'Console'
        j.close()

    so = os.environ.get('SO', '')
    sel = [c for c in casos if so in c.__name__]
    ok = 0
    for c in sel:
        try:
            c()
            ok += 1
            print(f'OK    console: {c.__name__.replace("_", " ")}')
        except Exception as e:
            print(f'FALHA console: {c.__name__.replace("_", " ")}\n        → {e}')
            if os.environ.get('DEPURAR'):
                traceback.print_exc()
    print(f'== Console: {ok}/{len(sel)} OK')
    shutil.rmtree(BASE, ignore_errors=True)
    return 0 if ok == len(sel) else 1


if __name__ == '__main__':
    sys.exit(main())
