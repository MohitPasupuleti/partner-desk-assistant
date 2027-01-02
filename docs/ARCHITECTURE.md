# Architecture

The assistant is one local service with a page in front of it. Everything inside the box runs on one computer. No model is called, and no agreement leaves the machine.

## The parts

```mermaid
flowchart LR
    Desk["Desk member"] --> Page["Page<br/>web/index.html"]
    subgraph Local["One computer, 127.0.0.1"]
        Page -- "POST /ask" --> API["FastAPI<br/>src/api.py"]
        API --> Names["Find the agreement<br/>by number or company name"]
        Names --> Flow["LangGraph flow<br/>src/flow.py"]
        Flow --> Index["BM25 index, 702 passages<br/>data/index/"]
        Flow --> Files["40 clean agreements<br/>data/clean/"]
        Zip["Handover ZIP"] -- "build_corpus, chunking, index" --> Index
        Zip --> Files
        Golden["Golden set<br/>39 questions"] -- "tools/run_golden.py" --> Flow
    end
```

The golden set tests the flow. It never feeds the answers. If the service could look up a golden question, its score would mean nothing.

The page and the golden set run the same graph. The score in `docs/EVAL_LOG.md` therefore describes the answers on the page, once the right agreement is found.

## The flow

```mermaid
flowchart TD
    Start([Question and agreement number]) --> V["validate_input"]
    V -- "valid" --> R["retrieve_evidence"]
    R -- "evidence passes its checks" --> M["mask_evidence"]
    M -- "masking is safe" --> S["select_quote<br/>at most 2 tries"]
    S -- "quote is in the file" --> A([Answer with the quote])
    V -- "invalid" --> D["decline"]
    R -- "no match, or needs review" --> D
    M -- "masking failed" --> D
    S -- "no clause found" --> D
    D --> N([Decline with a reason])
```

A broken step, such as a source file that changed, is an error and not a decline. The API returns status 500 and the page offers to try again.

## The API

`POST /ask` takes `{"question": "..."}` and returns:

| Field | When | What it holds |
|---|---|---|
| `status` | always | `answered` or `not_settled` |
| `answer` | always | One short sentence, with any warning about the register or missing text |
| `quote`, `file` | answered | The agreement's own words and the file they are in |
| `reason` | not settled | Why there is no answer: no clause, no document, a reference to confirm, or no agreement named |
| `agreement` | agreement found | Its number, such as `AGR-0000` |
| `details` | always | Four lines for "How this was checked" |

## Finding the agreement

The evaluation gives the flow an agreement number. People on the desk write company names. The API reads the two party names of each register row, and keeps only the words that appear in at most 3 agreements. The agreement with the most matching words wins. A tie is not guessed: the page asks which one.

On the golden set this finds the right agreement for 39 of 39 questions. Every one of those questions names a company, so this says nothing about misspelled names.

## Limits

- The page shows the clause. It does not explain it or say yes or no.
- Each question stands alone. "And how much notice?" needs the company name again.
- A name that is misspelled or missing from the register leads to "Which agreement is this about?".
- The page loads its two fonts from Google. Without a connection it uses the computer's own font. No question or agreement is sent.
- There is no login, so it must stay on `127.0.0.1`.
