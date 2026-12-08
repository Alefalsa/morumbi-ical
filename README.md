# Agenda iCal do MorumBIS (jogos + eventos)

Gera automaticamente um arquivo `.ics` com:
- **Jogos do São Paulo FC no MorumBIS** — extraídos da agenda oficial do clube
  (`saopaulofc.net/calendario-de-jogos`). Bem confiável: é a fonte oficial,
  estruturada, com data, horário e local de cada partida.
- **Shows/eventos não-futebolísticos** — extraídos das notícias da categoria
  "Eventos" do site oficial (`saopaulofc.net/categoria/eventos`) e de fontes
  externas cadastradas em `scraper/ticketed_events.py`. **Menos confiável**,
  porque o clube não publica uma agenda futura estruturada de shows. Esses
  eventos entram no calendário marcados como `TENTATIVE` (provisórios), com
  o link da fonte e, quando disponível, avisos de trânsito e bloqueios viários
  na descrição.

Um GitHub Actions roda isso todo dia às **03:17 de São Paulo (06:17 UTC)**
e commita o `.ics` atualizado no repositório, então você assina a URL do
arquivo no Google Calendar / Apple Calendar / Outlook e ele atualiza sozinho.

A descrição do calendário inclui a data e hora da última verificação
bem-sucedida, no fuso de São Paulo (com o deslocamento UTC). Cada atualização
substitui os eventos pela lista atual das fontes: eventos removidos das fontes
ou fora do período deixam de constar no calendário. Se não houver eventos
no período, publica um calendário vazio, com a verificação atualizada.

As páginas recentes de notícias servem para descobrir shows. Fontes oficiais
de shows futuros já publicados também são relidas a partir do `.ics` anterior,
mesmo depois de saírem dessas páginas. Uma fonte que responde 404/410 é tratada
como removida; erros de rede, permissão e servidor continuam interrompendo
a atualização para preservar o calendário anterior.

Avisos reconhecidos de cancelamento/adiamento não viram shows. Eles removem
eventos associados pelo link da fonte ou pela data e pelos termos específicos
do título. Quando o aviso informa datas, apenas essas apresentações são
removidas, mesmo que o link seja de um anúncio com vários shows. Anúncios
publicados depois do aviso não são removidos por ele; a comparação considera
hora e fuso (São Paulo quando o metadado não informa fuso). Os links e as
datas afetadas dos avisos oficiais ficam nos metadados até essas datas
passarem, inclusive para avisos que não repetem a data do anúncio original.
Isso evita que um anúncio antigo reapareça quando o aviso sair das páginas
recentes. Fontes de eventos cadastrados manualmente também
são consultadas novamente; eventos cancelados/adiados na API do Ticketmaster
são ignorados. Um adiamento não inventa uma nova data: ela precisa constar
de um anúncio válido ou da API.

---

## 1. Subir este projeto para um repositório seu no GitHub

```bash
cd morumbi-ical
git init
git add .
git commit -m "Setup inicial"
gh repo create morumbi-ical --public --source=. --push
# (ou crie o repo manualmente no github.com e faça git remote add origin ... && git push)
```

## 2. Habilitar permissão de escrita para o Actions

No repositório no GitHub: **Settings → Actions → General → Workflow
permissions** → selecione **"Read and write permissions"** → Save.

(Sem isso, o passo `git push` do workflow falha com erro 403.)

## 3. Rodar uma vez manualmente para gerar o primeiro `morumbis.ics`

Na aba **Actions** do repositório → workflow **"Atualizar agenda do
MorumBIS"** → **Run workflow**. Depois disso ele roda automaticamente todo
dia (veja o `cron` em `.github/workflows/update-ics.yml` se quiser mudar o
horário/frequência).

## 4. Assinar o calendário

A URL pública e sempre atualizada do seu `.ics` é:

```
https://raw.githubusercontent.com/SEU-USUARIO/morumbi-ical/main/morumbis.ics
```

- **Google Calendar**: "Outras agendas" → "+" → "Da URL" → cole o link acima.
- **Apple Calendar (iPhone/Mac)**: Ajustes → Calendário → Contas → Adicionar
  Conta → Outra → "Adicionar calendário assinado" → cole o link.
- **Outlook**: Adicionar calendário → Assinar da Web → cole o link.

Todos esses apps verificam a URL periodicamente (geralmente algumas vezes
por dia) e atualizam o calendário sozinhos — você não precisa reimportar o
arquivo manualmente.

## Confiabilidade

- Os testes rodam em pushes e pull requests, sem consultar os sites reais.
  Também rodam antes de cada geração automática, bloqueando a publicação
  se houver regressões.
- Publicações manuais e agendadas compartilham um grupo de concorrência:
  não rodam simultaneamente nem cancelam uma publicação em andamento.
- Cada execução de publicação tem limite de 15 minutos. Após as tentativas
  HTTP normais, timeouts, erros de conexão e respostas HTTP 408, 429 ou 5xx
  fazem o scraper sair com código **75**. O workflow espera **60 segundos**
  e tenta a geração inteira mais uma vez. Falhas de parser e outras falhas
  nas fontes saem com código **1**, sem essa repetição. Se a geração falhar,
  o calendário publicado e sua data de verificação permanecem inalterados.

---

## Rodando localmente (sem GitHub Actions)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v # testes locais, sem acesso às fontes
python build_ics.py                     # gera morumbis.ics com jogos + shows
python build_ics.py --no-shows          # só jogos (mais confiável)
python -m scraper.games                 # só testa/imprime os jogos no MorumBIS
python -m scraper.games --debug         # imprime TODOS os jogos (não só MorumBIS), em JSON
python -m scraper.shows --debug         # imprime os candidatos a show, em JSON
python -m scraper.ticketed_events       # mostra eventos de fontes externas
```

## Se o site oficial mudar de estrutura (scraper para de achar jogos)

O parser de jogos (`scraper/games.py`) foi feito para não depender de
classes CSS específicas — ele localiza os jogos pelo padrão de texto da
data (`DD/MM/AAAA`) e sobe na árvore HTML até achar o bloco do jogo. O local
precisa constar de um único cabeçalho `h4` dentro do card; texto extra antes
dele não é interpretado como estádio. Cards com estrutura de local inválida,
datas inválidas ou times não reconhecidos interrompem a atualização. Isso o
torna resistente a pequenas mudanças visuais, mas uma reforma grande do site
pode quebrá-lo. Para diagnosticar:

```bash
python -m scraper.games --debug
```

Se a lista vier vazia ou com nomes de time errados, abra
`https://www.saopaulofc.net/calendario-de-jogos/` no navegador, inspecione
o HTML de um card de jogo (botão direito → Inspecionar) e ajuste as
funções `_climb_to_card`, `_extract_venue` ou `_extract_teams_and_score`
em `scraper/games.py` de acordo com a nova estrutura.

O workflow do GitHub Actions **não sobrescreve o `.ics` anterior** quando
há falha ao consultar as fontes ou processar suas datas, ou quando o parser
não reconhece nenhum jogo na agenda oficial (nem mesmo passado) ou nenhum
post na categoria de eventos. Nesses casos, o job falha e a data da última
verificação bem-sucedida permanece inalterada. Isso é diferente de consultar
as fontes com sucesso e não encontrar eventos no período, o que é normal
entre temporadas. Uma mudança parcial no HTML ainda pode passar despercebida;
o scraper não consegue garantir que todos os eventos foram reconhecidos.

## Limitações conhecidas

- **Shows/eventos têm taxa de erro real.** O extrator de datas
  (`dateparser`) lê texto livre em português e pode errar, duplicar ou
  deixar passar datas — especialmente quando a notícia menciona várias
  datas no mesmo texto (ex: "shows nos dias 19, 21, 22 e 25"). Por isso
  esses eventos entram como `TENTATIVE`/"a confirmar": trate-os como um
  lembrete pra você ir confirmar no site oficial ou na notícia linkada, não
  como verdade absoluta.
- Datas sem ano usam a data de publicação da notícia como referência, nunca
  a data de cada nova execução. Sem metadados de publicação, exigimos ano
  explícito na data extraída; relatos retrospectivos reconhecidos são
  descartados por frase, sem excluir um anúncio futuro só porque ele também
  cita apresentações passadas. Títulos retrospectivos continuam sendo
  descartados integralmente. Cancelamentos e datas em texto livre continuam sendo
  heurísticos: avisos sem ligação, identidade ou data suficientes podem
  exigir ajuste manual. Uma notícia que não foi descoberta antes de sair
  da janela de páginas recentes ainda pode passar despercebida.
- O scraper de jogos depende de o site oficial continuar listando o nome
  do local da partida como "MorumBIS" (ou variações como "Morumbi"/"Cícero
  Pompeu de Toledo") — isso é tratado em `scraper/utils.py::VENUE_ALIASES`,
  edite essa lista se o clube trocar o nome de novo.
- Horário de jogo "A definir" entra como evento de dia inteiro (sem hora),
  pra não inventar um horário que não existe ainda.
