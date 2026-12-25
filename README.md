# Deckcheck

Upload a startup's pitch deck (PDF). Deckcheck finds its revenue, users and funding ask, then flags numbers and claims that don't hold up. Every flag comes with the slide number and the exact words.

It also:

- **answers your own questions** about the deck, and shows the slides it searched
- **lists what the deck leaves out,** from 10 things investors nearly always ask about
- **puts every number in one table** you can search and open in Excel
- **writes the questions to ask the founder,** most important first
- **keeps the decks you checked,** so you can open them again

![Start page](docs/start.jpg)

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

![Asking the deck a question](docs/ask.jpg)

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

Open http://localhost:8000. The first check also downloads a 65 MB search model, once.

Without the web page: `python app.py deck.pdf --out samples --ask "How does the company make money?"`

Tests, which need no key: `pip install -r config/requirements-dev.txt`, then `python -m pytest`

## How it works

Steps 2 and 3 are the RAG part. The three key numbers, the claim checks, the gap checks and your own questions all go through it. In the app, the yellow **RAG: what the AI read** button shows the retrieved pieces.

1. **Read.** Text comes straight from the PDF, with the position of every letter. Slides with pictures, very little text or loose numbers are also read by Gemini.
2. **Cut and embed.** Each slide is cut into pieces of up to 70 words. A piece never crosses two slides, so its slide number is always right. Footers and logos that repeat on many slides are left out.
3. **Retrieve.** Every question searches the pieces first. The AI answers from what came back.
4. **Compare.** The AI labels every number in the deck (what it measures, when, actual or forecast). Code then compares the ones that measure the same thing, and does sums: customers × price against revenue, growth year by year, a total against the "how many × how much each" on its own slide, and others the AI suggests. It also picks out pairs that may be one thing under two names, and the AI says yes or no to each.
5. **Check claims.** For each big claim, a second search looks for proof elsewhere in the deck. The AI then decides: backed up, partly, or no proof.
6. **Look for gaps.** Ten searches, one for each thing investors ask about. A topic counts as covered only with a quote from the deck.
7. **Check quotes.** Code looks for every quote on its slide. If the words aren't there, the quote is thrown out and listed in the report.

Your own questions go through the same steps: search, answer from the pieces, check the quotes.

The report shows the retrieved pieces for each question, their scores, and which ones were used. A score of 1 means the piece came first both by meaning and by words.

## Design choices

- **The AI reads, code decides.** AI is good at knowing that "ARR" and "run rate" are related, and bad at being exact. So comparing numbers, doing sums and checking quotes are plain Python.
- **Quotes are copied from the slide, not from the AI.** The AI only points to them. That is what makes "exact quote" true.
- **Search by meaning and by words.** Meaning alone misses exact numbers and names. Words alone miss "ARR" when you ask for revenue. Both rankings are merged with reciprocal rank fusion.
- **No vector database.** A deck has about 50 pieces. A NumPy array is enough.
- **Broken fonts are repaired.** Some PDFs store the wrong letters. The copy of Airbnb's early deck I tested looks fine, but its text comes out as nonsense, with every letter 9 places off. Deckcheck notices that a font's text doesn't look like English, finds the shift, and moves the letters back.
- **Embeddings run on your computer** (`bge-small-en-v1.5`), so search is free and has no limits.
- **Finding conflicts does not use search.** Search returns the best few pieces, so it could miss one of two conflicting numbers. That step looks at every number on every slide.
- **Small AI for copying, big AI for judging.** Google's free plan gave me 20 requests a day for each big model. So a small model reads the slides and labels the numbers, and a big one only judges claims and suggests sums. The sample deck needs 10 requests, 3 of them for a big model. Each question you ask is 1 more.
- **A slow or busy model doesn't stop the work.** If a model fails or takes over 25 seconds, the next one is asked too, and the first good answer wins. Answers are cached, so running a deck again costs nothing.
- **Title slides help the next slide.** "Planned Investment Round" is alone on slide 22 and the amount is on slide 23, so slide 23 is searched with that title attached.
- **No front-end framework.** The page is plain HTML, CSS and JavaScript. The 3D is CSS transforms, so there is no 3D library to download.

## The same number twice (bonus)

Two values are a conflict only if they measure the same thing, for the same period, and both are actuals or both are forecasts. These are not conflicts:

- Rounding: "~13,500" and "13.5K"
- Open ranges: "10K+" and "12,000"
- Different dates: 250,000 visits in 2007 and 1.25 million in 2011. This is listed under "Checked, and fine", with the reason. A number with no date is read as today's.
- A list on one slide: "Many (75%+), Most (~50%), Some (~10%)".
- Values more than ten times apart with no shared date. Those nearly always measure different things.

The two values can also have different names. That Airbnb deck uses "$80/night" for its sum, and right below it says "$70 is avg room price". That is flagged too.

The AI can call a number a forecast, but code only accepts that if the words in or right around the number say so ("will", "plan", "target"). Otherwise one wrong label could hide a real conflict.

## Limits

- It checks the deck against itself, not the outside world. A claim with proof can still be false.
- Two runs can differ. In my fresh runs on the sample deck the three numbers, the margin conflict and the two failed sums stayed the same, but the list of unproven claims changed a little.
- The sample was read by a small model only, because the big ones had reached their daily limit. Its reasons are sometimes shallow. The sample also says it used saved answers: I ran the deck several times while building.
- The AI can miss a claim or label a number wrongly. A checked quote proves the words are on the slide, not that the AI understood them.
- The list of what a deck leaves out is the AI's judgement. Code only checks the topics it says are covered.
- Words read from pictures can't be checked letter by letter, so they are marked "read off the picture" and have no highlight.
- Numbers shown only as bar heights or lines on a chart are not measured.
- A minus sign counts only for things that can be below zero, like profit or growth. Anywhere else it is read as a dash. Brackets, as in "($1.2M)", are not read as a minus.
- "2000 customers" is read as a number, but "2015 customers" is read as a year, because that is nearly always what it is in a table.
- Two values more than ten times apart are listed under "Checked, and fine", not as a conflict. A real slip that big, like $1M and $100M, would only show up there.
- Sums that are more than 4 times off are dropped, because that nearly always means the AI mixed up two different things. A real mistake that big would be missed.
- A check takes one to two minutes on the free plan, and longer when Google is busy.
- English decks only, up to 80 slides and 40 MB.
- Google may use what you send on the free plan to improve its products. Don't upload a private deck with a free key.
- Checked decks stay in the `data` folder until you remove them under "Your decks". That deletes the PDF, the slides, the report and the AI's saved answers. Decks checked from the command line only leave saved answers, in `data/cache`. Delete that folder to clear them.
- There is no login, so don't put it on the open internet as it is. It answers only under `localhost` and `127.0.0.1`, so other websites can't reach it through your browser. To use another name, put `DECKCHECK_HOSTS=that.name` in `.env`.
