# Resultado dos testes — MoobiTV

Última execução: 2026-12-06T13:56:39.720482+00:00 (UTC), em 06/12/2026.

## Coleta realizada

- Coleta completa: **sim**; nenhuma falha de catálogo registrada.
- Requisições auditadas: **519**.
- Consultas de busca/paginação: **42**.
- A busca geral precisou de duas páginas (24 + 17 itens); foi percorrida até `hasMore=false`.
- Todas as categorias foram consultadas até o fim. Nas categorias verificadas, a primeira página já encerrava a paginação.
- Inventário total: **471 conteúdos**: 23 canais, 14 filmes, 4 séries/programas, 29 temporadas e 401 episódios.
- Canais ao vivo: **23 títulos**, desdobrados em **147 sinais**, incluindo os grupos regionais expostos pelo site.
- Variantes únicas testadas: **384 URLs**.

## Reprodução

Foram realizadas duas coletas completas e duas rodadas de testes de todas as 384 URLs antes da entrega. Ambas apresentaram o mesmo total:

| Medida | Resultado |
|---|---:|
| URLs com vídeo decodificado | 341 |
| URLs inconclusivas | 43 |
| URLs com inatividade confirmada (404/410) | 0 |
| Sinais com ao menos uma variante decodificada | 145 |
| Sinais inconclusivos mantidos | 2 |
| Sinais mantidos na lista geral | 147 |

Os dois sinais inconclusivos são **TV Câmara** e **TV Escola**. Foram mantidos, com contador de inatividade zero. Não foram marcados como tocando. As 43 variantes inconclusivas incluíram respostas HTTP 503 (39), HTTP 403 (1) e três casos sem frames decodificados. Falhas de algumas variantes não impedem manter o sinal quando uma alternativa funciona.

O FFmpeg abriu o manifesto/arquivo e produziu frames de vídeo decodificados, procurando até 12 frames e até quatro segundos de mídia, com timeout de 20s por teste. Isso é mais forte que verificar HTTP 200 ou apenas ler metadados. **Não houve teste de áudio nem teste físico em uma TV/SS IPTV.** O resultado se aplica ao ambiente e horário desta execução; links podem mudar ou expirar.

## Listas verificadas

| Arquivo | Entradas M3U | Sinais únicos |
|---|---:|---:|
| `tv.m3u` | 293 | 147 |
| `moobitv.m3u` | 293 | 147 |
| `lista_confirmada.m3u` | 289 | 145 |
| `vod.m3u` | 0 | 0 |

Entradas repetidas em categorias diferentes são intencionais. As categorias da TV são: Agronegócio, Canais abertos, Educação, Infantil, Notícias, Públicos, Regional, TV aberta e Variedades.

Todos os filmes e os 401 episódios exigiram login e não expuseram uma URL direta pública utilizável. Foram inventariados, mas a autenticação não foi contornada. As 29 temporadas e quatro séries são contêineres sem URL direta reproduzível. Total de itens excluídos da M3U: **448** (415 exigem login; 33 são contêineres/sem URL direta). A ausência de entradas VOD é uma limitação real da fonte pública, não uma coleta incompleta. O gerador está preparado para `content-type="video"` assim que houver VOD público compatível.

## Testes automatizados

**11 testes passaram**, cobrindo:

- Exclusão somente na sexta falha confirmada; manutenção nas cinco anteriores.
- Persistência de removidos para impedir reaparecimento prematuro na sétima rodada.
- Reinclusão quando um canal removido volta a produzir vídeo.
- Inclusão de novos e zeragem do contador em sucesso.
- Preservação do estado durante oito rodadas com fonte incompleta.
- Preservação em resultados inconclusivos.
- Remoção após seis ausências em coletas completas, sem vídeo confirmado.
- Manutenção de um canal ausente do catálogo cujo link ainda toca.
- Seleção de variante alternativa funcional.
- Formatação M3U, categorias múltiplas, `#EXTSIZE: medium` e atributo de VOD.
- Respeito a login e preservação de grupos regionais.
- Paginação até a última página e detecção de paginação repetida.

As regras de seis atualizações foram exercitadas com resultados simulados controlados; não foi necessário esperar 36 horas. Os testes de reprodução e a coleta do catálogo foram reais.

## Verificação final do pacote

As quatro playlists foram reabertas em UTF-8 e comparadas exatamente com a geração a partir do estado final. Os totais de entradas e URLs foram conferidos. O workflow YAML foi analisado estruturalmente, e os testes Python passaram. O ZIP inclui o workflow oculto `.github/workflows/atualizar.yml` e o estado persistente. A implantação na conta GitHub do usuário ainda não foi executada.

**Privacidade:** o site expõe URLs com segmentos semelhantes a credenciais/tokens. Elas estão nas playlists, estado, catálogo e relatório para permitir reprodução e atualização. Comece com um repositório privado e não redistribua sem autorização. Veja o README para a diferença entre playlist importada manualmente e URL externa que a TV pode recarregar.
