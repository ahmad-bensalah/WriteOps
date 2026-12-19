# The whole project in simple words

Read this page first. It explains **what WriteOps is**, **what AI Application builds**, and **how the
steps fit together**, without technical words. Every technical word is explained in the
[glossary](glossary.md).

---

## 1. What is WriteOps?

A newspaper gets many **press releases** every day: official texts from ministries, companies, and so on.
A journalist must turn each one into a real **news article**. That takes time.

WriteOps helps the journalist:

1. The journalist pastes a press release into the app.
2. An **AI writes a first draft** of the article in about a minute. It also **checks the facts** against
   recent news.
3. The journalist **corrects** the draft.
4. An **editor approves** it and **publishes** it.
5. The journalist says what the AI did wrong (**feedback**), so the AI gets better.

The AI never publishes alone. **A human always decides.**

---

## 2. Who does what (the 4 teams)

| Team | Their job | Example |
|---|---|---|
| **Data Platform: data** (your friend) | Collects news from the internet and stores every event in a big archive (the "data lake") | Every 5 minutes it downloads new articles from news websites |
| **AI Application: the app** (you) | The website, the server behind it, and the AI that writes drafts | Sara pastes a press release → gets a draft |
| **LLMOps: AI quality** | Watches how good the AI is, manages the AI instructions (prompts) | "This prompt version makes fewer mistakes" |
| **MLOps Platform: platform** | Runs the servers, monitoring, and a small AI that classifies corrections | "Sara's correction is a *factual error*" |

The teams don't call each other directly. They exchange **events** (short messages like
"a press release arrived" or "an article was published") through **Kafka**, a shared message system.
Kafka works like a shared notice board: one team pins a message, and the other teams read it.

---

## 3. The demo story, from start to end

We use the same example everywhere in the docs:

> **Sara** (journalist) gets a press release: *"Tunisia and Italy signed a 200 million euro solar
> energy deal."* **Karim** is her editor. **Ali** is another journalist.

| # | What Sara/Karim see | What happens inside | Step |
|---|---|---|---|
| 1 | Sara logs in | The server checks her password and gives her a pass (token) that says "Sara, journalist" | 3 |
| 2 | Sara pastes the press release and clicks *Generate* | The server saves it in the database and answers "accepted" in milliseconds | 4 |
| 3 | — | The server also posts an event "press release received" on Kafka | 5 |
| 4 | — | The AI worker reads the event and starts working | 8 |
| 5 | Words of the draft appear live on her screen | The AI looks up recent news about the deal, writes the article, and checks each fact | 6, 7, 9, 10 |
| 6 | Sara sees the draft with a fact-check panel | "5 solar plants": ❌ not in the press release | 7 |
| 7 | Sara fixes the text and saves | A new version is saved; the AI's version is kept too | 4 |
| 8 | Karim approves and publishes | Only an editor may do this. Sara can't (she gets "forbidden"). | 3, 4 |
| 9 | Sara rates the draft 3/5: "factual error" | The feedback goes to LLMOps to improve the AI | 4, 5, 12 |

---

## 4. The steps and why they are in this order

You build a house from the bottom up: foundations, then walls, then the roof. Same here:

```
Step 1  Setup            the ground: project runs, settings, services started
Step 2  Database         where everything is stored
Step 3  Login and roles  who you are, what you may do
Step 4  API endpoints    the actions: submit, edit, approve, publish, feedback
Step 5  Events (Kafka)   tell the other teams (and our AI worker) what happened
Step 6  LLM wrapper      a safe way to talk to the AI models
Step 7  Agent            the AI's work plan: extract → research → write → check
Step 8  Worker           runs the agent when a press release arrives; waits for the human
Step 9  RAG              the AI searches recent news so it does not invent facts
Step 10 Live stream      words appear on screen while the AI writes
Step 11 Website          the screens Sara and Karim use
Step 12 LLMOps/MLOps Platform hooks   traces for LLMOps, correction classifier from MLOps Platform
Step 13 Monitoring       dashboards and alerts (Datadog), security
Step 14 Tests            prove everything works
Step 15 Packaging        one command starts everything + README + demo script
```

**Done so far: Steps 1–6.** The back end works: users, articles, versions, events, and a safe
connection to 3 AI providers.

---

## 5. The 3 ideas that come back in every step

1. **Never lose anything.** Every change is saved in the database first. Events are sent with a
   retry, and AI providers have a backup provider.
2. **Never trust input.** Every request is checked (who you are, what you may do, whether the data is valid),
   and the AI's answers are checked too (JSON validated, facts checked).
3. **Work with the other teams through contracts.** We use Data Platform's event format, LLMOps's
   tracing rules, and MLOps Platform's classifier API. We don't change their systems.

---

## 6. Where to go next

| You want to… | Read |
|---|---|
| understand a word | [Glossary](glossary.md) |
| understand one step | the step pages, in order: [1](01-setup.md) · [2](02-database.md) · [3](03-login-and-roles.md) · [4](04-api-endpoints.md) · [5](05-outbox-and-events.md) · [6](06-llm-wrapper.md) |
| run it yourself | [README](README.md) → "Start everything from zero" |
