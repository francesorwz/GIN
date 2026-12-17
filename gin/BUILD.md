# Compilação do GIN 2 RC1

O fork deriva da tag [VODKA 0.7.7](https://github.com/skuza-oss/vodka/tree/6a4f304a73eb96a7ba3504a956ec93f4d6527614). O produto GIN e o motor VODKA têm versões distintas. O identificador da compilação desta revisão é `gin2-077-6a4f304`.

## Código

| Parte | Linguagem | Responsabilidade |
|---|---|---|
| Motor e Perfil.exe | Rust | Tradução de instruções, leitura de recursos, validação dos saves, variáveis por processo |
| GIN Hub.exe | C# e Windows Forms | Interface, confirmação de partida, verificação e acompanhamento dos logs |
| Medir.py e Resumo.py | Python | Monitor opcional por PID e relatório local, sem participar da renderização |
| GPU | HLSL e Direct3D 12 | Shaders do motor, processamento de texturas e pipelines |
| Áudio e bibliotecas nativas | Rust, C e C++ | Detecção de instruções em execução, com caminhos alternativos quando AVX2 e FMA não estão disponíveis |

## Construir a partir de uma cópia limpa

Use Windows x64 com MSVC, SDK do Windows, DXC, .NET Framework 4.8, PowerShell 7 e o toolchain Rust 1.98.1 para MSVC x64. Instale os pré-requisitos do [projeto original](../README-VODKA.md). No PowerShell, na raiz do repositório, execute o comando abaixo.

```powershell
pwsh -NoProfile -File .\gin\Build.ps1
```

O primeiro build pode precisar de internet para o Cargo. Com as dependências disponíveis em cache, acrescente `-Offline`. O destino padrão é `dist/GIN2` e precisa estar livre. O comando não executa o jogo. O Hub não usa o launcher Tauri original.

Para verificar o Hub sem iniciar uma partida, use `GIN Hub.exe --self-test`. Os testes específicos da fila podem ser selecionados com o comando abaixo.

```powershell
cargo +1.98.1-msvc test --locked -p larp-hle --lib gin2_early_burst
```

A seleção de testes do RC também inclui o tradutor Ivy Bridge, memória, cache, DirectStorage, perfis de imagem e saves. Um teste offline não comprova FPS ou qualidade visual.

## Regras do perfil

- Os modos P e Q usam a mesma versão do motor, a mesma biblioteca e as mesmas configurações de imagem. O modo Q solicita tradução direta. Os dois preservam a prioridade de leituras antigas.
- O processamento antecipado depende de dois leitores principais, auxiliares disponíveis, até 12 processadores lógicos, menos de quatro E-cores identificados e `IVY_EARLY_BURST=1`. Só reduz o limiar normal de quatro para dois pedidos quando ambos os leitores estão ocupados. As prioridades urgentes e os limites de memória permanecem ativos.
- O cache de DirectStorage tem limites separados de 2 GiB para BCPack e ZLIB. A retenção em disco respeita uma margem de 6 GiB. A reserva de VRAM do perfil é de pelo menos 768 MiB.
- A primeira tradução após migrar da 0.7.6 depende do formato de cache VSH5. O modo rápido prioriza tradução e o modo de jogo ainda pode criar pipelines adicionais.
- A análise detalhada admite Python instalado em `%LOCALAPPDATA%/Programs/Python/Python3xx`. O monitor lê contadores locais e registra marcas numéricas com a janela do jogo em foco. A leitura de contadores por thread depende do módulo opcional psutil.

## Referências

O código de agendamento foi adaptado ao caso de dois leitores após comparar [a discussão de streaming](https://github.com/skuza-oss/vodka/issues/3236), [a proposta 3318](https://github.com/skuza-oss/vodka/pull/3318) e [a proposta 3861](https://github.com/skuza-oss/vodka/pull/3861). A última trata de uma configuração diferente. O GIN já solicita prioridade para leituras antigas. Consulte também [The Rust Performance Book](https://github.com/nnethercote/perf-book) e [orientações de DirectStorage da Microsoft](https://github.com/microsoft/DirectStorage/blob/main/Docs/DeveloperGuidance.md).

O [ZIP para Windows](https://github.com/francesorwz/GIN/releases/download/v2.0.0-rc.1/GIN-2-RC1-Windows-x64.zip) já traz o programa compilado. O botão **Source code** oferece o código para quem quiser compilar localmente. O pacote inclui o motor, os shaders de substituição do repositório, o Hub, o lançador de perfis, o guia, o monitor e o verificador de bibliotecas. Os binários dos fornecedores devem ser obtidos à parte pelo instalador de runtimes. O cache pessoal é gerado no computador de quem usa o GIN.

Para redistribuir uma compilação, use uma pasta de fontes sem dados pessoais e verifique também os binários. O Rust pode incluir o caminho da árvore de compilação pelo uso de `CARGO_MANIFEST_DIR`. Use um diretório neutro para o projeto e para o cache do Cargo. Exclua os símbolos de depuração e distribua somente os arquivos necessários, o código correspondente e as licenças.
