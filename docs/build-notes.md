# Build notes

The choices made while building and the reasons behind them, what has not been tested yet, and small things left alone.

## Not tested yet

- Kaggle, vLLM and the two models
- BIRD's real questions, answers and database. The code was tested on made-up data in the same format.
- Groq, Docker's `postgres:14` image, and Windows

## Choices

**The agents**

| Choice | Why | If it's wrong |
| --- | --- | --- |
| Both agents are told not to write the query in their reply | BIRD's prompt asks for a code block, and a model that obeys it would skip the tools | The practice rounds will show it |
| An agent's final query is run once before it is accepted | A query that fails is always wrong, and seeing the error gives the agent a chance to fix it | One extra query per question |
| The agents don't know they have 8 turns | Telling them could help or hurt, and practice can measure it | Some answers stop at the limit |
| A long value is cut at 80 characters, and a tool's answer at 4,000 | Some BIRD columns hold whole forum posts, and the model's memory is 16,000 tokens | Two numbers change |
| A conversation that outgrows that memory ends with the last query that worked | One long question would otherwise stop a whole run | Those questions are marked on that query |
| A prompt that is too long counts as wrong, in all three setups | The run could otherwise never finish | Those questions count against all three alike |
| A query that the checked-steps agent writes as plain text is added to its steps | It may use the steps by name | The query is longer than needed, with the same rows |
| Step names are lower-cased, a closing semicolon is dropped, and `contains` is optional | Each saves a wasted turn | Nothing is lost |
| A lookup that takes too long is explained to the model | It would otherwise stop the run | Nothing is lost |

**Scoring**

| Choice | Why | If it's wrong |
| --- | --- | --- |
| A log is refused if it came from another setup, model, commit or set of questions | Mixing two runs gives a score nobody ran | The run needs a new file name |
| If BIRD's own answer fails during a run, the question stays open | The answer key is at fault, not the model | The question is added to `dropped.json` |
| `dropped.json` lists each question that is left out, with the reason | The README has to say why | Two lines change |
| The log keeps every step, and the report averages how many there were | The failure review needs the steps | One line changes |
| Each gap is shown with its 95% range, and the report says when it could be chance | A small gap shouldn't look like a win | One line changes |
| The report only touches the README when asked | Practice scores can be printed without publishing them | One line changes |

**Kaggle and the database**

| Choice | Why | If it's wrong |
| --- | --- | --- |
| No new question starts after 11 hours | Kaggle ends a session at 12 hours and then saves nothing | One number changes |
| Results go to `results/<part>/<model>/<commit>/` | Runs of different code never mix | One path changes |
| The model settings come from two notebooks that ran on the same hardware | They can't be tested without a GPU | The trial stops at the start and shows the server's log |
| The notebook makes its own Python 3.12 | Kaggle's own version can change | One line changes |
| The notebook is tested by running every cell against a stand-in machine | That also catches mistakes in the notebook itself | Nothing is lost |
| The model client is tested against a small local server | A mistake there would only show up on Kaggle | Nothing is lost |
| `askdb.fetch` unpacks the database from the zip | Docker's PostgreSQL image has no unzip | About 1 GB more disk space |
| The database uses UTF-8, and sorts text by character code where the server can | Kaggle's own setting may not be UTF-8 | Text sorts differently, for BIRD's answers and ours alike |
| BIRD's files are split on line feeds only | A rare character inside a question would break the loading | Nothing is lost |

**The demo**

| Choice | Why | If it's wrong |
| --- | --- | --- |
| A visitor's question takes the place of the question in one of BIRD's own prompts | The demo then uses the prompt that is scored | The page says so the first time it is used |
| Each step appears on the page as it happens | The page is there to show the agent working | Nothing is lost |
| The model is asked to think briefly | Groq's free plan allows 8,000 tokens a minute | One setting changes |
| Docker's PostgreSQL uses port 5433 | Another PostgreSQL may already use 5432 | Two lines change |

## Left alone

- Ctrl+C during a run on your own computer waits for the questions that are already queued.
- When an error stops an answer, the demo page leaves closing the database connection to Python.
- A link between two tables shows only its first column when it has two.
