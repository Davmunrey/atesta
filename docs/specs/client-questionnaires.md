# Spec: answering clients' security questionnaires

- Requirement: FR-20. Builds on `requirement-register.md`, `written-policies.md`, `spreadsheet-import.md`,
  `audit-rehearsal.md` (its rules on a measure) and `work-plan.md`. It is the opposite of `supplier-assessment.md`:
  there the organization asks, here it answers.
- Issue: #727. Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner, 2026-12-25: "Dale si" to three pieces, this one the third, and "Sigue
  desarrollando producto".

## Problem

An organization's own clients send it security questionnaires, usually a spreadsheet with 50 to 300 questions, before
they sign or renew. Answering one means searching again for what Atesta already holds and writing "yes" from memory. A
"yes" given to a client is a commitment, and nobody notices when it stops being true.

"Client" is always the organization's client. Atesta's own customer is "the organization".

## What it never does

- Answer by itself. A proposal is not an answer until a person saves it, and Atesta sends nothing to the client.
- Use an AI model. Fixed rules over the organization's records: the same records give the same proposal (ADR-005).
- Say "yes" beyond the records. When the question asks for something they do not hold, it says so and proposes no value.

## Acceptance criteria

**Bringing the questions**
- [ ] A contributor (member, admin, owner) names the client and the questionnaire, optionally with the date the answer is
  due, and brings an `.xlsx` or `.csv` (the limits of `spreadsheet-import.md`) or pastes one question per line.
- [ ] Atesta recognises every sheet with questions: the header row and the columns of the question, the answer, the
  comment, the client's own number and the section, in Spanish and English, whatever their case or accents. Without a
  header it takes the column whose cells are questions. A person can change it, or leave a sheet out, and sees what
  would be read before anything is recorded.
- [ ] A line with nothing but a heading is the section of the questions below it, not a question. The preview
  lists the ones that stand where the questions are, and a person can say that they are questions.
- [ ] A template's own text in the cells to answer ("Select one", or the same words in most of them) is no answer.
- [ ] A sheet with a column to tick for each answer is recognised as such: nothing is written in those columns, and it says so.
- [ ] 1 to 1,000 questions of up to 4,000 characters. More is refused, never cut.
- [ ] What the file already has as an answer is kept as a proposal, so an earlier questionnaire can be brought to start with.
- [ ] The file is untrusted (rule 5) and never stored: Atesta keeps its name, its SHA-256 and where each answer goes.

**What Atesta proposes**, for each question, the first of:
- [ ] **The same question answered before**, in any questionnaire not dropped: that answer, with its client and date.
  Never for a question that depends on the one before it ("if yes, please describe"), or with no topic and asked twice in one
  questionnaire: the same words mean something else in another place. A similar question follows the same rule.
- [ ] **What the file had** in the answer.
- [ ] **A similar question answered before**, among the 3,000 latest different ones, shown beside the question it answered, so a person sees the difference.
- [ ] **The records.** A question is recognised as one or two topics of `catalog/client_questions.yaml`, which names common
  controls and never a framework (rule 9). A person can choose another topic, or none.
  - It reads the measures of the followed frameworks behind those controls, their manual review, their automated
    checks and the approved policies, and cites each one. A framework where nobody has assessed any measure of the topic
    is left out while another one tells: an organization follows several and assesses them one at a time.
  - The text says only that: which measures the organization declares implemented, the policy approved and its date, the
    last review and the last automated check. In the questionnaire's language.
  - It proposes a value only when the question asks for one thing, in the affirmative, and nothing more than its topic:

    | Value | When |
    |---|---|
    | Yes | every measure is assessed and implemented, and no review or check says otherwise |
    | Partly | every measure is assessed, and some is implemented or partly implemented |
    | No | every measure is assessed, and none is implemented |

  - Otherwise there is no value and it says why: no topic, several topics, an open question, a wording where "yes" may
    be the bad answer ("have there been any breaches?"), words the records do not cover (they are listed), measures not assessed, records that contradict
    each other, a document that no approved policy covers, or a topic whose measures are broader than the question (an
    authentication measure does not prove a second factor), or a named tool or fact that no measure is about (an RTO, an EDR).
- [ ] A question with none of the four is left blank, and says so.

**Answering**
- [ ] A contributor saves a value (yes, partly, no, not applicable), a text of up to 4,000 characters, or both. Each save is a
  new row; the latest counts.
- [ ] **All at once:** only the answers already given to the very same question that the records do not contradict, and those the file had.
- [ ] **Contradicted:** an answer of "yes" is marked when the records of its topic say that a measure is not implemented or
  only partly, or a review or check fails. It is marked the same way after it is sent: that is a statement a client is
  relying on. "Partly" is marked when nothing is implemented. Atesta does not change the answer.
- [ ] An implemented measure with no evidence, or evidence nobody can open, is said beside the proposal: the client may ask for it.

**Giving it back**
- [ ] **The client's own workbook:** the person chooses the same file again; Atesta checks its SHA-256 and writes the answers in
  their cells, in the words of the cell's own list when it has one. Nothing else in the file changes. A cell with a
  formula refuses the file and nothing is written.
- [ ] An answer replaces all the file had for its question, comment included. One that cannot go whole where it belongs (a
  word its list does not have, a list Atesta cannot read, a cell merged with another question's) is counted, and the person
  is told to check it.
- [ ] With no comment column, value and text share the answer's cell. A question without an answer stays empty.
- [ ] **A table** with questions and answers as Word, Excel, CSV or Markdown (`document-downloads.md`), for a portal or an email.
- [ ] A contributor marks it sent, with the date. Its answers are then fixed until it is reopened. A questionnaire can
  be dropped, and taken back.

**Everywhere**
- [ ] A person in charge and, while it is open, its date in "Mi trabajo", the plan, the due list and the notices.
- [ ] An external auditor does not see questionnaires (403) or their dates. Only people, not API keys.
- [ ] RLS on the three tables; another organization's questionnaire is 404.
- [ ] Audit events: `client_questionnaire.created`, `.updated`, `.answered`, `.sent`, `.reopened`, `.dropped`, `.exported`, with counts and
  ids, and no name or text.
- [ ] Spanish and English. 375 and 1280 pixels, light and dark, keyboard, axe.

## Out of scope

- An AI model that writes answers. `ai-drafts.md` adds a draft of the text, off by default; the proposals here stay fixed rules.
- Reading a questionnaire in Word or PDF, or filling in a client's portal: paste the questions.
- Files where each possible answer has its own column to tick, `.xlsm` and `.xls`.
- Attaching evidence to an answer, and a public page of answers (FR-21).
- Facts Atesta does not hold (number of employees, insurance): the first answer is typed, and the next ones reuse it.

## Design notes

- `atesta_core/client_questions.py`: recognising a question, comparing two, and the value the records support.
  `atesta_core/questionnaire_sheet.py`: columns, headings and questions of a sheet. Both pure.
- `atesta_core/workbook.py` gains `put` (text into named cells, everything else byte for byte) and `lists` (the words a cell admits).
- Module `compliance`: `client_topics.py` (the catalog file), `client_records.py` (what the records say about a topic),
  `client_files.py` and `client_questionnaires.py`. Proposals are computed when read, never stored, so they follow the records.
- Within a control, a topic can name the beginnings of the words its measures have in their title, in Spanish and English:
  "copias de seguridad" does not cite the continuity plan. A topic whose words no title has cites nothing.
- Tables `client_questionnaires` (updated: names, date, state), `client_questions` (updated: only the topic a person
  chose) and `client_answers` (append-only).
- The topics are Atesta's own words, not reviewed by a qualified person, like the rest of the drafts.

## Test plan

- **Core:** recognition over a fixed set of questions in both languages, the words that must block a value, similar and
  opposite questions, headings, columns, `put` and `lists` on workbooks saved by openpyxl and on hostile ones.
- **Postgres:** each source of a proposal from real records, values and reasons, contradictions after sending, roles,
  isolation, the auditor, limits, the same file, events, dates and the person in charge.
- **Web unit:** the three ways in, answering, reasons, both languages.
- **Browser:** bring a file, answer, send; 1280 and 375, axe. By hand: a workbook filled in and opened again.
