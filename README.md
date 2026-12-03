# 🌴 BC250 Beach Setup

Painel de preparação e diagnóstico da AMD BC-250 para **CachyOS** e **Bazzite**. O objetivo é simplificar a configuração do ambiente de emulação PS5, reunindo verificações, orientações e ações compatíveis com cada distribuição.

> **Projeto em desenvolvimento.** A imagem abaixo é uma prévia conceitual. O instalador e o aplicativo ainda não estão disponíveis.

![Prévia conceitual da interface BC250 Beach Setup](assets/preview.svg)

## Funcionalidades previstas

- Detecção automática do CachyOS ou Bazzite.
- Painel de diagnóstico: kernel, Mesa, Vulkan, VRAM, GTT, TTM, swap e serviços.
- Indicadores de status e ações específicas para cada sistema.
- Seleção de pasta de jogo ou arquivo ZAR autorizado.
- Relatórios de erros e orientações de recuperação.

## Instalação (CachyOS e Bazzite)

**Comando previsto — ainda não executar:** será disponibilizado quando o instalador estiver implementado e testado.

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/isaacalvex/BC250-Beach-Setup/main/install.sh)"
```

O instalador deverá detectar a distribuição, instalar o aplicativo e seu serviço local de usuário e criar um atalho na área de trabalho e no menu de aplicativos. A instalação deverá solicitar confirmação antes de mudanças administrativas, sem misturar pacotes Arch e Bazzite.

## Compatibilidade

| Sistema | Integração prevista |
| --- | --- |
| CachyOS | pacman e componentes compatíveis do MastaG |
| Bazzite | AppImage ou Decky, conforme disponibilidade |

A compatibilidade com GTA VI não está confirmada. O projeto não distribui jogos, chaves ou arquivos protegidos.

## Referências

- [MastaG — linux-cachyos-bc250](https://github.com/MastaG/linux-cachyos-bc250)
- [MastaG — KytyPS5-Native](https://github.com/MastaG/KytyPS5-Native)
