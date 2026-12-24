# Console (`macbook-console`)

As mensagens do sistema e os relatórios de falhas, no estilo do Console do macOS (Sequoia). O nome visível vem da
marca (chave `console`); nas duas marcas é "Console".

- Barra lateral: **Dispositivos** (este computador: as mensagens ao vivo) e **Relatórios**: Relatórios de Falhas
  (`coredumpctl`, quando o systemd-coredump está instalado), Relatórios de Diagnóstico (`/var/crash/*.crash` do
  apport, sem o bloco binário), Diário do Sistema (journal desta inicialização, só os erros, o kernel e a anterior),
  Logs do Sistema (arquivos legíveis de /var/log) e Logs do Usuário (`~/.xsession-errors`, `~/.local/share/…log…`).
- **Iniciar/Pausar** (⌥⌘R) liga o `journalctl -f -o json`; **Agora** volta à mensagem mais nova; **Limpar** (⌘K);
  **Recarregar** (⌘R); **Informações** (⌘I) mostra o painel de detalhes; **Compartilhar** salva a seleção.
- Tabela Tipo (bolinha amarela = erro, vermelha = falha) / Hora / Processo / Mensagem; PID, Subsistema e Categoria
  pelo menu do cabeçalho ou Visualizar ▸ Colunas. **Todas as Mensagens | Erros e Falhas** (⇧⌘E).
- Busca com fichas como a do Mac: `processo:kwin`, `mensagem:"não encontrado"`, `subsistema:sddm`, `pid:123`,
  `tipo:erro` (falha, erro, padrão, info, depuração); texto solto vale para qualquer campo; `-` na frente exclui.
  Enter transforma o texto em ficha; clicar na ficha troca o campo ou liga "Não Contém"; ⌫ no campo vazio apaga a
  última. Nos relatórios e logs, a busca filtra as linhas e destaca o texto.
- Copiar (⌘C) e Salvar… (⌘S) / Salvar Seleção… (⇧⌘S) em texto: `data hora  Tipo processo[pid]: mensagem`.
- Leve: buffer de no máximo 20 mil mensagens (descarta as antigas em blocos), a tabela só recebe as linhas novas e é
  atualizada no máximo 4 vezes por segundo, só quando chegam linhas. Na VM: 0% de CPU pausado e ~0,25% transmitindo.
- Sem root nem os grupos `adm`/`systemd-journal`, o journal só mostra as mensagens do próprio usuário: a barra diz
  "só deste usuário".
- Claro/escuro seguindo o sistema; `POMAR_TEMA=claro|escuro` força. Opções: `--iniciar`, `--erros`,
  `--buscar 'processo:sddm'`, `--falhas`, `--diagnostico`, `--diario`, `--logsis`, `--logusu`.

Instalação: `sudo bash instalar.sh` (ou `--remover`). Testes: `python3 teste_console.py [binário]`, com journalctl
e coredumpctl falsos (`CONSOLE_JOURNALCTL`, `CONSOLE_COREDUMPCTL`) e /var falso (`CONSOLE_RAIZ`).
