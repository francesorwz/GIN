<div align="center">

# GIN 2 · Ivy Bridge

**Um Hub em português para testar o VODKA em PCs com processadores Intel sem AVX2.**

[Baixar para Windows x64](https://github.com/francesorwz/GIN/releases/download/v2.0.0-rc.1/GIN-2-RC1-Windows-x64.zip) · [Notas da versão](https://github.com/francesorwz/GIN/releases/tag/v2.0.0-rc.1) · [Instalar](#primeiro-uso) · [Compilar](gin/BUILD.md) · [English](#english)

![O GIN Hub com os perfis de imagem, CPU, geração de quadros e preparação de shaders](gin/Hub.png)

</div>

## Por que o GIN existe

O GIN foi criado para estudar compatibilidade com Intel Ivy Bridge e investigar travadas e carregamento de texturas em máquinas com poucos núcleos. Cada pessoa escolhe o próprio perfil e faz suas medições localmente.

O GIN parte do [VODKA 0.7.7 de skuza](https://github.com/skuza-oss/vodka/releases/tag/v0.7.7). O motor identifica instruções que o processador não oferece e traduz as operações suportadas pelo projeto na imagem em memória. O Hub reúne a seleção da pasta, os perfis de CPU e imagem, o aquecimento e os relatórios. A instalação do jogo fica separada.

> **Candidato a lançamento.** Os testes desta versão são offline. Ainda não há uma medição controlada de FPS, tempo de carregamento em partida ou qualidade das texturas. O suporte a outras combinações de CPU e GPU precisa de validação.

## Primeiro uso

1. Baixe **[GIN-2-RC1-Windows-x64.zip](https://github.com/francesorwz/GIN/releases/download/v2.0.0-rc.1/GIN-2-RC1-Windows-x64.zip)** e extraia o pacote inteiro em uma pasta nova, fora do diretório do jogo. Ele já inclui o Hub e o motor. Para compilar por conta própria, escolha **Source code** e siga o [guia de compilação](gin/BUILD.md).
2. Na pasta gerada, execute **Instalar runtimes.cmd** com acesso à internet. O script do VODKA verifica D3D12, DLSS, Streamline e SDL3. As bibliotecas de terceiros vêm dos respectivos fornecedores.
3. Abra **GIN Hub.exe**. Clique em **Selecionar** e indique sua própria cópia local compatível. Em **Verificar instalação**, confira os arquivos e caminhos antes de prosseguir.
4. **Aquecer shaders** é opcional. O total exato aparece depois da busca nos arquivos. Ao terminar, o Hub informa quantos shaders foram preparados. O modo rápido adia parte da compilação das pipelines para o uso.
5. Para iniciar uma partida, clique em **Jogar** e confirme. O Hub não abre o jogo durante a verificação ou o aquecimento.

**Ambiente alvo** — Windows x64, processador Ivy Bridge com AVX, SSE4.2 e F16C, GPU NVIDIA com D3D12 compatível com os [requisitos do motor](README-VODKA.md) e driver atualizado. A geração DLSS 2× exige hardware compatível. Desmarque a opção em outras placas. O Hub usa .NET Framework 4.8. O relatório detalhado é opcional e usa Python 3.11 a 3.15 instalado por usuário pelo instalador do Python para Windows.

## Qual perfil usar?

| Opção no Hub | Quando usar | O que muda |
|---|---|---|
| **1080p · Qualidade** | Primeiro teste de nitidez | Entrada prevista de 1280 × 720, saída de 1920 × 1080 e alvo de categorias de 4096 MiB |
| **720p · Equilibrado** | Comparar o custo da resolução | Escala de 58% com o mesmo alvo de categorias |
| **720p · Economia** | Testar pressão de memória | Alvo de 2816 MiB, com possível redução de detalhe |
| **P · Paralelo** | Ponto de partida | Até três tradutores de comandos, com limite adaptativo |
| **Q · Direto** | Investigar pausas em movimento | Tradução direta dos comandos |
| **Leitura antecipada** | Comparar filas de carregamento | Com dois leitores ocupados, permite ajuda a partir de dois pedidos comuns pendentes, em vez de quatro |
| **Frame Gen 2×** | GPU compatível | Intercala quadros com DLSS e mantém o Reflex ativo |

O alvo de 4096 MiB permite manter os limites originais das categorias quando o conjunto do título é menor. Ele não pré-aloca 4 GiB da placa. Mais detalhe pode aumentar o custo de memória, leitura e renderização. O Hub usa o perfil Series S e pede 30 FPS base.

## Como comparar uma mudança

Faça o mesmo percurso duas vezes, mantendo a câmera, o horário e o restante das opções. Compare também uma cena parada. Altere uma opção de cada vez. Com o monitor ativo, use **Ctrl + Alt + 7** para marcar uma textura ruim, **8** para veículo, **9** para colisão e **T** para travada. Depois de sair, confira **Desempenho**. O pico de espera é uma medida da fila inteira. Ele não identifica o objeto em tela.

## Saves, cache e retorno à versão anterior

- O programa compilado localmente usa `%LOCALAPPDATA%\GIN2\Dados` e `%LOCALAPPDATA%\GIN2\cache` por padrão. A biblioteca é independente. Outras versões podem ter progresso diferente.
- Faça backup antes de migrar. O GIN não procura nem substitui os saves de outros programas. Se o menu mostrar uma lista vazia inesperada, saia sem criar uma partida nova.
- Na migração de 0.7.6 para 0.7.7, espere uma nova tradução de shaders e reconstrução de pipelines. Blobs de driver compatíveis podem ser reutilizados. Preserve a pasta antiga.
- Para voltar, feche o GIN e use o executável da instalação anterior. O progresso posterior não é sincronizado.
- Os relatórios em `bancada` são locais. Remova informações pessoais e caminhos antes de compartilhar um log.

## Contribuidores

**[@francesorwz](https://github.com/francesorwz)** criou o projeto GIN, mantém este fork e conduz os testes de uso que orientam os perfis do Hub.

O GIN nasce do trabalho de [skuza e colaboradores do VODKA](https://github.com/skuza-oss/vodka), da comunidade LarpCity e de [Elzu400 e colaboradores do port Ivy Bridge](https://github.com/Elzu400/vodka-ivybridge). A [proposta de Koaio](https://github.com/skuza-oss/vodka/pull/3318) ajudou a orientar os testes da fila de leitura. O desenvolvimento contou com assistência do Codex.

## Código e licença

O motor e o lançador de perfis usam Rust. O Hub usa C# e Windows Forms. Os relatórios opcionais usam Python. Os shaders de substituição usam HLSL. Veja [como compilar e validar](gin/BUILD.md), a [documentação do VODKA](README-VODKA.md) e a [licença GPL-3.0](LICENSE).

Projeto independente. Não inclui o jogo, seus arquivos, saves, caches pessoais ou binários proprietários dos SDKs. Cada pessoa fornece sua própria cópia compatível, instala as bibliotecas e gera seu cache de shaders. Os shaders de substituição em `shader-replace` são compilados do código público do motor.

## English

GIN 2 is an experimental Windows x64 fork of VODKA 0.7.7 for Ivy Bridge systems without AVX2. The Portuguese Hub offers offline checks, fast shader preparation, CPU and image profiles, and optional DLSS frame generation. Extract the [Windows ZIP](https://github.com/francesorwz/GIN/releases/download/v2.0.0-rc.1/GIN-2-RC1-Windows-x64.zip) or [build from source](gin/BUILD.md). Run **Instalar runtimes.cmd**, open **GIN Hub.exe** and select your own compatible game folder. Back up your saves before migration. This release candidate has offline validation only. Gameplay performance and visual quality remain unverified.
