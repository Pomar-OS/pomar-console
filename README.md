🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Console

As mensagens do sistema ao vivo, com busca por fichas, Erros e Falhas, relatórios de falhas e os logs.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Console](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/console.webp)

## O que faz

- Iniciar e Pausar o streaming do journal; Agora volta à mensagem mais nova; Limpar (⌘K)
- Bolinhas amarelas para erros e vermelhas para falhas; o botão Erros e Falhas mostra só elas
- Busca com fichas como no Mac: processo:, mensagem:, subsistema:, pid:, tipo:; um "-" exclui
- Painel de detalhes (⌘I) com hora, processo, PID, unidade do systemd, usuário e comando
- Relatórios de Falhas (systemd-coredump), Relatórios de Diagnóstico (apport), Diário do Sistema, Logs do Sistema e do Usuário
- Copiar (⌘C) e Salvar a seleção ou tudo em texto (⌘S, ⇧⌘S)
- Leve: guarda até 20 mil mensagens e atualiza a tela no máximo 4 vezes por segundo

## Atalhos

| Atalho | O que faz |
|---|---|
| ⌥⌘R | iniciar/pausar |
| ⌘K | limpar |
| ⌘I | detalhes |
| ⇧⌘E | só erros e falhas |
| ⌘F | buscar |
| ⌘S / ⇧⌘S | salvar tudo / a seleção |

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

