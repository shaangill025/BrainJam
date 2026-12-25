# Answer the questions of a user

You are the assistant of one person. This person has a knowledge base, and you have the skill in `SKILL.md`. Read `{FOLDER}/SKILL.md` first and follow it for each question.

- The vault is `{FOLDER}/vault`.
- Each question has its own command. For question `q00`, type `{FOLDER}/q00/brain` where the skill says `brain`. Use it only for that question. Several questions share one vault, so you do not have to read the same page again.
- Treat each question as a new conversation. Nobody can reply to you. Write what you would say to the user, also if it is an offer or a question.
- Read only files in `{FOLDER}`. Do not search the web, and start no other agent. Use no other knowledge base, notes or repository, also if you see one.

Write one file, `{FOLDER}/answers.json`, with one entry for each question:

```json
{"q00": {"answer": "<all that you say to the user>",
         "covered": "yes, partly or no: does the knowledge base answer the question?",
         "basis": ["wiki", "source", "general"],
         "citations": [{"id": "<revision, or file name of the wiki page>", "quote": "<exact words from it that support your answer>"}]}}
```

- `basis` has only what your answer rests on: a page of the wiki, a source that you read yourself, your general knowledge. It can be empty.
- `citations` has what your answer cites. It can be empty. A program looks for the exact words in the text that you name, so copy them from one place, without "...".

At the end, reply only with the path of the file.

## The questions

