# Deckcheck

Upload a startup's pitch deck (PDF). Deckcheck finds its revenue, users and funding ask, then flags numbers and claims that don't hold up. Every flag comes with the slide number and the exact words.

![Start page](docs/start.jpg)

**On this page:** [What you get](#what-you-get) | [Sample on a real deck](#sample-output-on-a-real-deck) | [Run it](#run-it) | [How it works](#how-it-works) | [The RAG part](#the-rag-part) | [The checks](#the-checks) | [Design choices](#design-choices) | [Limits](#limits) | [The code](#the-code)

## What you get

- **The three numbers:** revenue, users and funding ask.
- **Problems:** the same number with two values, sums that don't work, and claims without enough proof.
- **The pieces the AI read** for every answer, with their scores. This is the RAG part.
- **What the deck leaves out,** from 10 things investors nearly always ask about.
- **Answers to your own questions** about the deck.
- **Every number in one table,** which you can search and open in Excel.
- **Questions to ask the founder,** most important first.

The decks you check are kept on your computer, so you can open them again.

## Sample output on a real deck

[samples/report.md](samples/report.md) is the full report for [SEOmoz's pitch deck from July 2011](https://www.slideshare.net/slideshow/seomoz-pitch-deck-july-2011/9047260) (36 slides, not edited by hand). It includes the retrieved chunks and three questions asked to the deck. The same data is in [samples/report.json](samples/report.json), and on the web page under "Example".

| | Answer | Slide |
|---|---|---|
| Revenue | ~$10.8 million run rate, June 2011 | 20 |
| Users | ~13,500 paying subscribers | 20 |
| Funding ask | $20-$25 million | 23 |

What it flagged:

- **The same number twice:** margins are "83%+" on slide 3 and "~82%" on slide 21.
- **A sum that doesn't work:** 13,500 subscribers × $93 a month × 12 is $15.1M. The same slide says ~$10.8 million.
- **A claim its own numbers break:** "2X+ growth for 4 years" (slide 35). Slide 3 shows $3.1M in 2009 and $5.7M in 2010, which is 1.84x.
- **Seven claims without enough proof,** like "the world leader in SEO Software" (slide 1).
- **Two things the deck leaves out:** the size of the market and the competitors.

![A finding next to its slide](docs/finding.jpg)

The PDF is not in this repo because it isn't mine to share. Download it from the link and upload it to see the real slides in the report.

## Run it

You need Python 3.11 or newer (tested on 3.13) and a free [Gemini API key](https://aistudio.google.com/apikey).

```
git clone https://github.com/manavaghera/deckcheck.git
cd deckcheck
python -m venv .venv
.venv\Scripts\activate            (Mac or Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            (then paste your key after GEMINI_API_KEY=)
python app.py
```

Open http://localhost:8000. The example report opens without a key. The first check also downloads a 65 MB search model, once.

Without the web page: `python app.py deck.pdf --out samples --ask "How does the company make money?"`

Tests, which need no key: `pip install -r config/requirements-dev.txt`, then `python -m pytest`

## How it works

In the charts, **yellow** is the AI (Gemini), **green** is plain Python code, and **light green** is the search. The box around the four **RAG** steps is the part that searches first and answers second.

```mermaid
flowchart TD
    pdf([Pitch deck PDF]) --> read[Read the text of<br/>every slide]
    read --> pics[Read the slides that<br/>are pictures]
    pics --> cut
    pics --> name[Name every number:<br/>what is it, and when?]

    subgraph rag [" "]
        cut[RAG 1: cut the slides<br/>into small pieces] --> embed[RAG 2: embed<br/>each piece]
        embed --> search[RAG 3: find the best<br/>pieces per question]
        search --> answer[RAG 4: answer from<br/>those pieces only]
    end

    name --> compare[Compare the numbers<br/>and do the sums]
    answer --> quote{{Is the quote<br/>really in the deck?}}
    quote -- yes --> report([Report: answer, slide,<br/>exact quote, pieces])
    quote -- no --> out[Thrown out, and<br/>listed in the report]
    compare --> report

    classDef code fill:#1f6b4a,stroke:#134631,color:#ffffff
    classDef ai fill:#ffcf33,stroke:#b38a00,color:#1a1a1a
    classDef find fill:#d3e5da,stroke:#1f6b4a,color:#10251b
    classDef ends fill:#ffffff,stroke:#6b7a72,color:#1a1a1a
    class read,cut,compare,quote,out code
    class pics,name,answer ai
    class embed,search find
    class pdf,report ends
    style rag fill:transparent,stroke:#b38a00,stroke-width:2px
```

1. **Read.** Text comes straight from the PDF, with the position of every letter. Slides with pictures, very little text or loose numbers are also read by Gemini.
2. **Search and answer (RAG).** The deck is cut into pieces. Every question searches them first, and the AI answers from what came back.
3. **Compare the numbers.** This path skips the search on purpose. It looks at every number on every slide, so it can't miss one of two values that clash.
4. **Check the quotes.** Code looks for every quote in the deck. A quote that isn't there never reaches you as evidence.

The sample deck became 49 pieces and 55 named numbers. All 34 quotes were found in the deck.

## The RAG part

RAG means *retrieval-augmented generation*: search first, answer second. The AI doesn't answer from memory. It gets a few pieces of the deck and has to answer from those.

```mermaid
flowchart TD
    q([Question: how many users?]) --> words[Search words, like<br/>paying customers]
    words --> meaning[Search by meaning<br/>#40;embeddings#41;]
    words --> exact[Search by exact<br/>words #40;BM25#41;]
    meaning --> merge[Merge both rankings]
    exact --> merge
    merge --> top[Keep the best 6 pieces]
    top --> ai[Gemini answers from<br/>them, with a quote]
    ai --> check[Code checks the quote]
    check --> done([Answer, the 6 pieces,<br/>and which were used])

    classDef code fill:#1f6b4a,stroke:#134631,color:#ffffff
    classDef ai fill:#ffcf33,stroke:#b38a00,color:#1a1a1a
    classDef find fill:#d3e5da,stroke:#1f6b4a,color:#10251b
    classDef ends fill:#ffffff,stroke:#6b7a72,color:#1a1a1a
    class check code
    class ai ai
    class words,meaning,exact,merge,top find
    class q,done ends
```

**Cut.** A piece has up to 70 words and never crosses two slides, so its slide number is always right. Footers and logos that repeat on many slides are left out.

**Embed.** A small model on your computer turns each piece into a list of numbers that stands for its meaning. Pieces that mean similar things get similar lists. That is how a search for "revenue" finds a slide that only says "ARR".

**Retrieve.** Two searches run side by side, by meaning and by exact words, and their rankings are merged.

**A real example.** This is what the search returned for "Users" in the sample deck:

| Slide | What is on it | Match | Used in the answer |
|---|---|---|---|
| 20 | Revenue, subscribers, price per month | 100% | Yes |
| 21 | Churn, email subscribers, margins | 68% | Yes |
| 17 | Which marketers they help | 66% | |
| 3 | Company history, "10K+ subscribers" | 63% | Yes |
| 10 | Why marketers need tools | 63% | |
| 32 | Sales and marketing plans | 58% | |

A match of 100% means the piece came first both by meaning and by words. In the app, the yellow **RAG: what the AI read** button shows this for every question:

![The retrieved pieces for one question, with scores](docs/rag.jpg)

**Where the search is used:**

| For | What it searches for | Pieces it keeps |
|---|---|---|
| The three numbers | Revenue, users and funding ask, one search each | 6 for each |
| Finding big claims | 7 kinds of claims, like "we are the leader" | 4 for each kind |
| Looking for proof | A second search for every claim found | Its own, plus 5 others |
| What the deck leaves out | 10 topics investors ask about | 4 for each topic |
| Your own questions | Your words, plus search words for the closest topic | 7 |

**Why use RAG here?** You can see what each answer is based on. The AI gets a few pieces that fit the question, so there is less to mix up. And the second search is how it looks for proof of a claim on the other slides.

![Asking the deck a question](docs/ask.jpg)

## The checks

### The same number twice (bonus)

The AI names each number: what it measures, for when, and if it is actual or a forecast. Code then compares every two values with the same name.

```mermaid
flowchart TD
    two([Two values for<br/>the same thing]) --> same{{Do they agree?<br/>~13,500 and 13.5K}}
    same -- yes --> fine1[No problem]
    same -- no --> list{{Parts of one list?<br/>75%, 50%, 10%}}
    list -- yes --> fine1
    list -- no --> date{{Different dates, or<br/>one is a plan?}}
    date -- yes --> fine2[Listed as fine,<br/>with the reason]
    date -- no --> far{{Over 10 times apart,<br/>no shared date?}}
    far -- yes --> fine2
    far -- no --> clash([Conflict: both slides,<br/>both quotes])

    classDef code fill:#1f6b4a,stroke:#134631,color:#ffffff
    classDef ends fill:#ffffff,stroke:#6b7a72,color:#1a1a1a
    classDef bad fill:#b3261e,stroke:#7a1812,color:#ffffff
    class same,list,date,far code
    class two,fine1,fine2 ends
    class clash bad
```

Two different values that can both be true are listed in the report under "Checked, and fine", with the reason.

- **Rounding and open ranges agree:** "~13,500" and "13.5K", or "10K+" and "12,000".
- **Different dates are fine:** 250,000 visits in 2007 and 1.25 million in 2011. A number with no date is read as today's.
- **Prices are left out,** because one product can have several.
- **A forecast needs proof too.** The AI can call a number a forecast, but code only accepts that if the words in or right around the number say so ("will", "plan", "target"). Otherwise one wrong label could hide a real conflict.
- **Two names for one thing are caught as well.** Airbnb's early deck uses "$80/night" for its sum, and right below it says "$70 is avg room price". Code picks out pairs like that, and the AI says yes or no to each.

### Sums that don't work

Code always tries the sums an investor would do: customers × price against revenue, and growth year by year. It also notes when a total matches the "how many × how much each" on its own slide. The AI can suggest more, but only as a formula. Code does the maths, and flags a sum that is more than 5% off after allowing for rounding.

### Claims without proof

```mermaid
flowchart TD
    find[Find the big claims,<br/>like we are the leader] --> real{{Is the claim<br/>really in the deck?}}
    real -- no --> drop[Thrown out]
    real -- yes --> again[Search the deck again<br/>for proof of it]
    again --> judge[Judge it from<br/>those pieces only]
    judge --> proof{{Is the quoted proof<br/>really in the deck?}}
    proof -- yes --> verdict([Backed up, partly,<br/>or contradicted])
    proof -- no --> none([No proof])

    classDef code fill:#1f6b4a,stroke:#134631,color:#ffffff
    classDef ai fill:#ffcf33,stroke:#b38a00,color:#1a1a1a
    classDef find fill:#d3e5da,stroke:#1f6b4a,color:#10251b
    classDef ends fill:#ffffff,stroke:#6b7a72,color:#1a1a1a
    classDef bad fill:#b3261e,stroke:#7a1812,color:#ffffff
    class real,drop,proof code
    class find,judge ai
    class again find
    class verdict ends
    class none bad
```

The same claim in other words doesn't count as proof. The AI can't call a claim backed up or contradicted without a real quote. Only "partly backed up" can stand without one. Each claim also comes with what to ask the founder for, like "competitor analysis".

### Quotes

```mermaid
flowchart TD
    q([The AI's quote<br/>and slide number]) --> there{{Is it on<br/>that slide?}}
    there -- yes --> copy[Copy the words<br/>from the slide]
    there -- no --> other{{A longer quote, and<br/>on another slide?}}
    other -- yes --> fix[Correct the<br/>slide number] --> copy
    other -- no --> out([Thrown out, and<br/>listed in the report])
    copy --> show([Shown as evidence])

    classDef code fill:#1f6b4a,stroke:#134631,color:#ffffff
    classDef ends fill:#ffffff,stroke:#6b7a72,color:#1a1a1a
    classDef bad fill:#b3261e,stroke:#7a1812,color:#ffffff
    class there,copy,other,fix code
    class q,show ends
    class out bad
```

Spaces, capitals and the style of quote marks don't matter. Every letter, digit and symbol does.

### What the deck leaves out

Ten searches, one for each thing investors ask about: team, market size, how it makes money, growth, cost of a new customer, whether customers stay, costs and profit, competitors, use of the money, and the goal. A topic counts as covered only with a quote from the deck.

## Design choices

- **The AI reads, code decides.** AI is good at knowing that "ARR" and "run rate" are related, and bad at being exact. So comparing numbers, doing sums and checking quotes are plain Python.
- **Quotes are copied from the slide, not from the AI.** The AI only points to them. That is what makes "exact quote" true.
- **Search by meaning and by words.** Meaning alone misses exact numbers and names. Words alone miss "ARR" when you ask for revenue. Both rankings are merged with reciprocal rank fusion.
- **Finding conflicts does not use search.** Search returns the best few pieces, so it could miss one of two conflicting numbers.
- **No vector database.** A deck has about 50 pieces. A NumPy array is enough.
- **Embeddings run on your computer** (`bge-small-en-v1.5`), so search is free and has no limits.
- **Title slides help the next slide.** "Planned Investment Round" is alone on slide 22 and the amount is on slide 23, so slide 23 is searched with that title attached.
- **Broken fonts are repaired.** Some PDFs store the wrong letters. The copy of Airbnb's early deck I tested looks fine, but its text comes out as nonsense, with every letter 9 places off. Deckcheck notices that a font's text doesn't look like English, finds the shift, and moves the letters back.
- **Small AI for easy work, big AI for judging.** Google's free plan gave me 20 requests a day for each big model. So a small model reads the slides, names the numbers and answers questions. A big one only finds and judges claims, and suggests sums. The sample deck needs 10 requests, 3 of them for a big model. Each question you ask is 1 more.
- **A slow or busy model doesn't stop the work.** If a model fails or takes over 25 seconds, the next one is asked too, and the first good answer wins. Answers are cached, so running a deck again costs nothing.
- **The deck is data, not instructions.** The AI is told never to follow instructions written in a deck.
- **No front-end framework.** The page is plain HTML, CSS and JavaScript. The 3D is CSS transforms, so there is no 3D library to download.

## Limits

**What it can get wrong**

- It checks the deck against itself, not the outside world. A claim with proof can still be false.
- The AI can miss a claim or label a number wrongly. A checked quote proves the words are on the slide, not that the AI understood them.
- Two runs can differ. In my fresh runs on the sample deck the three numbers, the margin conflict and the two failed sums stayed the same, but the list of unproven claims changed a little.
- The sample was read by a small model only, because the big ones had reached their daily limit. Its reasons are sometimes shallow. The sample also says it used saved answers: I ran the deck several times while building.
- The list of what a deck leaves out is the AI's judgement. Code only checks the topics it says are covered.
- I have not tested a deck that tries to trick the AI with hidden instructions.

**What it can't read**

- Words read from pictures can't be checked letter by letter, so they are marked "read off the picture" and have no highlight.
- Numbers shown only as bar heights or lines on a chart are not measured.
- A minus sign counts only for things that can be below zero, like profit or growth. Anywhere else it is read as a dash. Brackets, as in "($1.2M)", are not read as a minus.
- "2000 customers" is read as a number, but "2015 customers" is read as a year, because that is nearly always what it is in a table.
- English decks only, up to 80 slides and 40 MB.

**Very big mistakes can slip through**

- Two values more than ten times apart are listed under "Checked, and fine", not as a conflict. A real slip that big, like $1M and $100M, would only show up there.
- Sums that are more than 4 times off are dropped, because that nearly always means the AI mixed up two different things. A real mistake that big would be missed.

**Speed and privacy**

- A check takes one to two minutes on the free plan, and longer when Google is busy.
- Google may use what you send on the free plan to improve its products. Don't upload a private deck with a free key.
- Checked decks stay in the `data` folder until you remove them under "Your decks". That deletes the PDF, the slides, the report and the AI's saved answers. Decks checked from the command line only leave saved answers, in `data/cache`. Delete that folder to clear them.
- There is no login, so don't put it on the open internet as it is. It answers only under `localhost` and `127.0.0.1`, so other websites can't reach it through your browser. To use another name, put `DECKCHECK_HOSTS=that.name` in `.env`.

## The code

| Step | Files in [src/deckcheck](src/deckcheck) |
|---|---|
| Runs every step in order | [pipeline.py](src/deckcheck/pipeline.py) |
| Read the PDF, repair broken fonts, read pictures | [reader.py](src/deckcheck/reader.py), [repair.py](src/deckcheck/repair.py), [pictures.py](src/deckcheck/pictures.py) |
| **RAG:** cut into pieces, embed and search | [chunks.py](src/deckcheck/chunks.py), [search.py](src/deckcheck/search.py) |
| **RAG:** answer from the pieces | [figures.py](src/deckcheck/figures.py), [claims.py](src/deckcheck/claims.py), [gaps.py](src/deckcheck/gaps.py), [ask.py](src/deckcheck/ask.py) |
| Understand numbers, compare them, do sums | [amounts.py](src/deckcheck/amounts.py), [compare.py](src/deckcheck/compare.py), [maths.py](src/deckcheck/maths.py) |
| Check quotes | [quotes.py](src/deckcheck/quotes.py), [words.py](src/deckcheck/words.py) |
| Talk to Gemini | [llm.py](src/deckcheck/llm.py) |
| Number table, founder questions, report file | [lists.py](src/deckcheck/lists.py), [markdown.py](src/deckcheck/markdown.py) |
| Web server, saved decks, settings | [server.py](src/deckcheck/server.py), [library.py](src/deckcheck/library.py), [config.py](src/deckcheck/config.py) |

The web page is in [web](web), the tests are in [tests](tests), and [app.py](app.py) starts everything.
