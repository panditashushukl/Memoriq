export const JSON_SCHEMA_EXAMPLE = {
  questions: [
    {
      type: "mcq",
      question_text:
        "In MongoDB, ___ is used to enforce uniqueness across documents in a collection.",
      options: [
        {
          text: "A unique index",
          is_correct: true,
          explanation:
            "Correct: Unique indexes reject duplicate values for the indexed field.",
        },
        {
          text: "A foreign key",
          is_correct: false,
          explanation:
            "Incorrect: MongoDB does not enforce SQL-style foreign key constraints natively.",
        },
      ],
    },
    {
      type: "qa",
      front: "What HTTP status code indicates a resource was successfully created?",
      back: "201 Created",
    },
  ],
};

export const JSON_SCHEMA_EXAMPLE_TEXT = JSON.stringify(JSON_SCHEMA_EXAMPLE, null, 2);

export function buildAiCopyPrompt(topicPlaceholder = "[INSERT YOUR TOPIC OR NOTES HERE]"): string {
  return `Generate a strictly valid JSON object of spaced-repetition flashcards for the topic below.

RULES:
1. Root object MUST contain a "questions" array.
2. Each entry MUST have "type": "mcq" OR "qa".
3. For "mcq":
   - "question_text": string (you may use "___" — three underscores — for fill-in-the-blank segments).
   - "options": array of 2 to 6 objects, each with:
     - "text": non-empty string
     - "is_correct": boolean (STRICTLY ONE option true per MCQ)
     - "explanation": concise string explaining why the option is right or wrong (or null to omit)
4. For "qa":
   - "front": concise question prompt
   - "back": accurate answer
5. Output ONLY raw JSON (no prose before or after).

EXACT JSON SCHEMA EXAMPLE:
${JSON_SCHEMA_EXAMPLE_TEXT}

TOPIC / SOURCE NOTES:
${topicPlaceholder}`;
}
