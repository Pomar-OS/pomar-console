# Integrar: Console (`macbook-console`)

Tudo está em `scripts/remote/arquivos/console/`. Fora desta pasta nada foi alterado. Sem pacote novo: usa
`python3-pyqt5` e o `journalctl` do systemd. Opcional: `systemd-coredump` (preenche Relatórios de Falhas; sem ele a
seção explica e as falhas continuam nos Relatórios de Diagnóstico do apport). Não proponho instalá-lo por padrão
(grava núcleos em disco e muda o caminho do apport/drkonqi) — ver a decisão abaixo.

## 1. Instalação (75-macos.sh)

```bash
# Console (estilo macOS): mensagens ao vivo do journal, relatórios de falhas e logs
bash "$ARQ/console/instalar.sh" || aviso "Console não instalado"
```

No bloco `--remover`:

```bash
  bash "$ARQ/console/instalar.sh" --remover || true
```

Opcional (decisão do dono, não está no instalar.sh): para o Console ver as mensagens de todo o sistema, como no Mac,
pôr o usuário no grupo do journal (vale no próximo login):

```bash
usermod -aG systemd-journal "$DESKTOP_USER"
```

## 2. Colheita/Apps (pasta Utilitários)

Nada a fazer: `macos/launchpad.py` já tem `'macbook-console.desktop': UTILITARIOS` no `MAPA`.

## 3. Testes (85-testes.sh)

```bash
teste_app "Console"              console/teste_console.py /usr/local/bin/macbook-console
```

Na checagem "Programas do menu da maçã", acrescentar `macbook-console`. Capturas:

```bash
  app 55-console                 macbook-console --iniciar
  app 55b-console-erros          macbook-console --iniciar --erros
  app 55c-console-diagnostico    macbook-console --diagnostico
```

## 4. Marca

Chave nova `console`: `pomar` e `apple` = "Console" (`console.genero=m`). O app já usa "Console" sem a chave.

## 5. docs/DECISOES.md

| Data | Decisão | Motivo |
|---|---|---|
| 2026-12-24 | Console próprio (`macbook-console`, PyQt5) sobre o `journalctl -f -o json` | O KDE não tem um visor de logs com a cara do Console do Mac; o journal é o motor (sem serviço novo). Tabela Tipo/Hora/Processo/Mensagem, Erros e Falhas, busca com fichas (processo:, mensagem:, subsistema:, pid:, tipo:, "-" nega) |
| 2026-12-24 | Buffer de 20 mil mensagens, tela atualizada no máximo a cada 250 ms e só quando chegam linhas | Na VM: 0% de CPU pausado, ~0,25% de um núcleo transmitindo; sem recriar o modelo a cada linha (beginInsertRows) |
| 2026-12-24 | Relatórios de Falhas = systemd-coredump (se instalado); Relatórios de Diagnóstico = /var/crash (apport) | O Ubuntu usa o apport por padrão; o `.crash` aparece legível, sem o bloco base64 do CoreDump |
| 2026-12-24 | O usuário não entra no grupo systemd-journal automaticamente | Ler o journal de todo o sistema é uma permissão a mais; sem ela o Console mostra as mensagens do usuário e avisa "só deste usuário". Fica como opção no 75-macos.sh |

## 6. scripts/publicar/apps.py

```python
    dict(repo='pomar-console', nome='Console', en='Console', pagina='console',
         papel='Console', papel_en='Console',
         fontes=['console'], bin='macbook-console', imagens=['console', 'console-erros'],
         resumo='As mensagens do sistema ao vivo, com busca por fichas, Erros e Falhas, relatórios de falhas e os logs.',
         resumo_en='Live system messages with token search, Errors and Faults, crash reports and log files.',
         itens=['Iniciar e Pausar o streaming do journal; Agora volta à mensagem mais nova; Limpar (⌘K)',
                'Bolinhas amarelas para erros e vermelhas para falhas; o botão Erros e Falhas mostra só elas',
                'Busca com fichas como no Mac: processo:, mensagem:, subsistema:, pid:, tipo:; um "-" exclui',
                'Painel de detalhes (⌘I) com hora, processo, PID, unidade do systemd, usuário e comando',
                'Relatórios de Falhas (systemd-coredump), Relatórios de Diagnóstico (apport), Diário do Sistema, Logs do Sistema e do Usuário',
                'Copiar (⌘C) e Salvar a seleção ou tudo em texto (⌘S, ⇧⌘S)',
                'Leve: guarda até 20 mil mensagens e atualiza a tela no máximo 4 vezes por segundo'],
         itens_en=['Start and Pause the journal stream; Now jumps to the newest message; Clear (⌘K)',
                   'Yellow dots for errors and red for faults; the Errors and Faults button shows only those',
                   'Mac-style token search: process:, message:, subsystem:, pid:, type: (also in Portuguese); a "-" excludes',
                   'Details pane (⌘I) with time, process, PID, systemd unit, user and command',
                   'Crash Reports (systemd-coredump), Diagnostic Reports (apport), System Journal, System and User Logs',
                   'Copy (⌘C) and Save the selection or everything as text (⌘S, ⇧⌘S)',
                   'Lightweight: keeps up to 20 thousand messages and redraws at most 4 times a second'],
         atalhos=[('⌥⌘R', 'iniciar/pausar', 'start/pause'), ('⌘K', 'limpar', 'clear'),
                  ('⌘I', 'detalhes', 'details'), ('⇧⌘E', 'só erros e falhas', 'errors and faults only'),
                  ('⌘F', 'buscar', 'search'), ('⌘S / ⇧⌘S', 'salvar tudo / a seleção', 'save all / the selection')]),
```

EQUIVALENCIAS (macOS → Pomar):

| pt | en |
|---|---|
| Console → Console (`macbook-console`) | Console → Console (`macbook-console`) |
| Console ▸ Iniciar (streaming) → Iniciar/Pausar (⌥⌘R), sobre o journal do systemd | Console ▸ Start (streaming) → Iniciar/Pausar (⌥⌘R), on the systemd journal |
| Console ▸ Erros e Falhas → Erros e Falhas (⇧⌘E) | Console ▸ Errors and Faults → Erros e Falhas (⇧⌘E) |
| Console ▸ Relatórios de Falhas → Relatórios de Falhas (systemd-coredump) e Relatórios de Diagnóstico (apport) | Console ▸ Crash Reports → Relatórios de Falhas (systemd-coredump) and Relatórios de Diagnóstico (apport) |
| Console ▸ busca processo:/mensagem:/subsistema: → as mesmas fichas | Console ▸ process:/message:/subsystem: search → the same tokens |

## 7. Capturas

Para as páginas: `docs/imagens/console.png` (streaming, claro, com detalhes) e `docs/imagens/console-erros.png`
(Erros e Falhas, escuro). As da VM estão no relatório do agente.
