# MoobiTV → M3U para SS IPTV

Projeto pronto para GitHub Actions, com catálogo público, coleta assíncrona, teste real de decodificação de vídeo e estado persistente. Não contorna login, DRM, geobloqueio ou outros controles de acesso.

## O que está incluído

- `gerar_m3u.py`: coleta, seleção de URLs alternativas, testes e geração.
- `.github/workflows/atualizar.yml`: execução automática a cada seis horas e execução manual.
- `moobitv.m3u`: lista geral, incluindo sinais não confirmados ainda dentro da política de retenção.
- `tv.m3u`: apenas TV ao vivo, recomendada para este pedido.
- `lista_confirmada.m3u`: somente sinais com vídeo decodificado na última execução.
- `vod.m3u`: apenas conteúdos sob demanda com URL direta pública compatível. Pode conter apenas o cabeçalho se nenhum VOD público estiver disponível.
- `estado_canais.json`: estado dos canais, contadores e registros de canais removidos.
- `catalogo.json`: inventário de canais, filmes, temporadas e episódios, incluindo itens sem link público.
- `auditoria_coleta.json`: páginas consultadas, paginação e erros.
- `relatorio.json`: teste de todas as URLs e resultado resumido.
- `ultima_execucao.json`: resumo operacional.
- `tests/`: testes automatizados de paginação, persistência e M3U.
- `rodar_windows.bat`: teste local isolado em ambiente virtual.
- `RESULTADO_TESTES.md`: resultado da execução realizada antes da entrega.

## Como a coleta completa funciona

O site usa JavaScript e uma API pública `/api/catalog`. A análise dos arquivos públicos do site identificou que “Carregar mais” consulta `/api/catalog/search` com o número da página. O projeto consulta diretamente **a mesma paginação**, até `hasMore=false`, em vez de simular cliques sem necessidade.

1. Consulta a página inicial do catálogo.
2. Percorre todas as páginas das buscas geral, canais, filmes e séries.
3. Consulta as categorias de cada tipo e percorre todas as páginas de cada categoria.
4. Percorre o sitemap público, inclusive sub-sitemaps, caso existam.
5. Abre o detalhe de cada conteúdo e percorre recursivamente temporadas e episódios.
6. Coleta todos os grupos regionais e todas as variantes de URL expostas publicamente.
7. Testa todas as variantes e escolhe uma que produza vídeo; mantém o link anterior se ele continuar tocando.

A concorrência HTTP é limitada a quatro consultas ao catálogo; o teste padrão usa seis tarefas. Há retries no catálogo. Se o formato da API mudar, uma paginação repetir resultados ou uma consulta falhar, a coleta é marcada como incompleta: **não avança os contadores de remoção**. Uma indisponibilidade total preserva os arquivos anteriores e informa falha ao workflow. Não há um limite arbitrário de páginas que silenciosamente corte a coleta.

Não há extração de links ocultos em contas privadas. Nem todos os itens catalogados podem entrar em uma M3U: páginas HTML, players do YouTube/Vimeo, séries sem episódios públicos e conteúdos que exigem login são registrados com motivo de exclusão.

## Regra das seis atualizações

- Novo sinal com URL compatível entra imediatamente; se o teste for inconclusivo, não é apresentado como confirmado.
- Se qualquer variante produzir vídeo, o sinal é ativo, o contador zera e escolhe-se uma variante funcional.
- Um sinal só é excluído depois de **seis rodadas completas com inatividade confirmada** de todas as suas variantes (HTTP 404/410).
- Se desaparecer do catálogo em seis coletas completas e o último link não produzir vídeo, também é removido. Se o link ainda tocar, permanece mesmo ausente do catálogo.
- HTTP 401/403/429/451/5xx, timeout, erro de rede, possível DRM e falha de decodificação sem prova conclusiva **não significam inatividade**. Quando o sinal ainda está no catálogo, uma rodada inconclusiva interrompe a sequência de inatividade confirmada.
- Uma coleta incompleta congela os contadores. Não apague `estado_canais.json`: sem ele não há persistência entre atualizações.
- Canais removidos ficam em `removed_entries` para não reaparecerem automaticamente a cada nova coleta ainda mortos. São reintegrados quando voltam a produzir vídeo.

Com execuções regulares a cada 6h, seis falhas representam aproximadamente 36h; isso pode variar por atrasos do agendador e rodadas inconclusivas.

## SS IPTV

A lista utiliza UTF-8, URLs diretas, nomes e logos, `group-title`, `#EXTGRP` e:

```m3u
#EXTM3U
#EXTSIZE: medium
#EXTINF:-1 tvg-id="exemplo" tvg-name="Exemplo" group-title="Categoria do site" content-type="video",Exemplo sob demanda
#EXTSIZE: medium
#EXTGRP:Categoria do site
https://exemplo.org/video.mp4
```

**O valor correto é `medium`, sem acento**, e não `médium`.

VOD usa `content-type="video"`; TV ao vivo usa `content-type="stream"`. A barra de progresso depende também de duração conhecida e suporte a busca temporal no arquivo/servidor; o atributo sozinho não transforma um stream ao vivo em VOD.

Um conteúdo pode pertencer a várias categorias no site. Para preservar cada categoria na interface do SS IPTV, ele aparece uma vez em cada categoria, com o mesmo link. Por isso o número de entradas M3U pode ser maior que o número de sinais. Sinais regionais mantêm o rótulo regional publicado pelo site; sinais únicos usam o título original do canal. A categoria de fallback “Sem categoria” só é usada quando o site não informa nenhuma.

Não se trata de um proxy ou transcodificador. O SS IPTV/televisor precisa suportar o codec e alcançar a URL diretamente. A validação com FFmpeg é uma evidência de vídeo reproduzível no ambiente de teste, **não garantia de reprodução ou áudio na sua TV**. Links podem expirar ou depender de IP/localização.

## Implantar no GitHub

1. Extraia o ZIP. Crie um repositório e envie **o conteúdo da pasta**, não apenas a pasta externa.
2. Inclua a pasta oculta `.github/workflows`, `requirements.txt`, `tests` e todos os arquivos de estado/listas/relatórios.
3. Recomenda-se começar com um **repositório privado**: algumas URLs públicas fornecidas pelo site contêm segmentos semelhantes a credenciais/tokens. Este pacote contém essas URLs para reprodução. Não publique ou redistribua links sem a autorização necessária. O relatório também contém URLs de reprodução.
4. Em **Settings → Actions → General → Workflow permissions**, permita **Read and write permissions**, se a política da conta permitir.
5. Em **Actions → Atualizar lista MoobiTV → Run workflow**, execute uma vez manualmente.
6. Confira o resultado e os arquivos atualizados. O cron é `17 */6 * * *`: 00:17, 06:17, 12:17 e 18:17 UTC (21:17 do dia anterior, 03:17, 09:17 e 15:17 em Brasília, UTC−3).
7. O GitHub pode atrasar ou omitir execuções agendadas; não é um temporizador com garantia de horário. Em repositórios públicos inativos, tarefas agendadas podem ser desativadas após 60 dias.

O estado é gravado no repositório em um único commit junto com listas e relatórios. A execução usa a branch padrão. Evite editar os arquivos gerados durante uma execução. Se houver um push concorrente, o workflow falha sem sobrescrever suas alterações; os resultados ficam no artefato de diagnóstico para recuperação. Um fluxo disparado manualmente em outra branch ainda publica na branch padrão.

### Carregar a lista na TV

- **Repositório privado:** baixe `tv.m3u` e use a importação de playlist pelo portal oficial SS IPTV. Uma URL raw privada geralmente não funciona diretamente na TV; **não coloque tokens de acesso do GitHub na URL da TV**.
- **Se houver autorização para publicar em repositório público:** abra `tv.m3u` no GitHub, use **Raw** e copie essa URL HTTPS para uma lista externa no SS IPTV. O padrão será `https://raw.githubusercontent.com/SEU_USUARIO/SEU_REPOSITORIO/SUA_BRANCH/tv.m3u`.
- O agendamento atualiza o arquivo hospedado; o SS IPTV também precisa recarregar a playlist. Uma lista importada manualmente não se sincroniza automaticamente com o GitHub.
- Para experimentar somente os canais confirmados na última rodada, use `lista_confirmada.m3u`.

## Teste local no Windows sem alterar outros aplicativos

1. Instale Python 3.11 ou superior.
2. Tenha FFmpeg disponível. Para instalação portátil, baixe o pacote Essentials do fornecedor Gyan e extraia `ffmpeg.exe` e os executáveis associados para a subpasta `ffmpeg/bin` do projeto. A origem é `https://www.gyan.dev/ffmpeg/builds/`.
3. Execute `rodar_windows.bat`. Ele cria `.venv` somente no projeto e adiciona a pasta do FFmpeg ao PATH **apenas durante essa execução**.
4. O teste local usa timeout de 40s e quatro tarefas. Abra as playlists no VLC e depois confira no SS IPTV.
5. O resultado local substitui os arquivos do projeto. Para que a automação do GitHub use esse estado atualizado, envie também os JSON atualizados ao repositório.

Não é necessário instalar Node.js nem Playwright para esta versão: a API pública entrega os dados que o JavaScript do site carrega. Não são usados navegadores, túneis ou serviços locais.

## Executar manualmente no Linux/macOS

Na pasta do projeto, com Python e FFmpeg instalados:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python gerar_m3u.py --output . --workers 6 --timeout 25
```

Opções: `--output` define a pasta de saída; `--workers` vai de 1 a 12; `--timeout` de 5 a 120 segundos; `--seconds` de 1 a 20. O teste padrão procura até 12 frames, durante até quatro segundos de mídia, limitado pelo timeout. Só verifica decodificação de vídeo; não testa áudio, EPG ou o dispositivo SS IPTV.

## Limitações e manutenção

- O catálogo e os links podem mudar depois da entrega. Consulte `ultima_execucao.json` e `relatorio.json` para o horário UTC e os resultados atuais.
- O estado não é um cache de autenticação. Não adicione senhas, cookies ou tokens privados ao repositório.
- Este projeto não fornece EPG: o pedido não incluiu uma fonte XMLTV.
- Retenção protege contra exclusões prematuras, mas a lista geral pode conter sinais temporariamente sem reprodução. Isso é intencional e distinto da lista confirmada.
- `vod.m3u` vazio de entradas não é omissão do catálogo: consulte os motivos de exclusão em `catalogo.json`.
- Toda utilização deve respeitar os direitos dos conteúdos e as condições da fonte.
