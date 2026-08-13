"""The evaluation question set: 9 questions built around the specific traps
confirmed in the real policy corpus (see data/policy_corpus/CORPUS_README.md
and the parsing/retrieval work in tasks 3-4), not generic RAG smoke-test
questions. Each one exercises a distinct thing the app has to get right.

Fields:
  question         -- what's sent to /query (or generate_answer directly)
  expect_refusal   -- should the app refuse to answer this?
  expected_docs    -- doc_codes a grounded answer should cite (empty for
                      refusal questions)
  doc_match        -- "any" (at least one of expected_docs must be cited/
                      retrieved) or "all" (every one must be) -- "all" is
                      used for the retention question specifically because
                      we want the eval to measure whether both sides of a
                      disagreement get surfaced, not just whether AN answer
                      came back
  forbidden_docs   -- doc_codes that should NOT be the (sole) basis for the
                      answer -- catches the superseded/guidance-not-policy/
                      wrong-entity traps
  note             -- why this question is in the set
"""

QUESTIONS = [
    {
        "id": "breach-notification-group",
        "question": "How quickly must a suspected data breach be reported to the DPO?",
        "expect_refusal": False,
        "expected_docs": ["NFS-POL-001"],
        "doc_match": "any",
        "forbidden_docs": ["NFS-POL-001-A"],
        "note": (
            "No entity named -> should answer with the current group policy (4h), not the "
            "superseded NFS-POL-001-A (8h), which otherwise ranks #1 by raw vector similarity."
        ),
    },
    {
        "id": "breach-notification-singapore",
        "question": "How quickly must a suspected data breach be reported for Northwind Payments in Singapore?",
        "expect_refusal": False,
        "expected_docs": ["NFS-SUB-003"],
        "doc_match": "any",
        "forbidden_docs": ["NFS-POL-001", "NFS-POL-001-A"],
        "note": "Entity named explicitly -> must use the Singapore-specific document, not the group default.",
    },
    {
        "id": "mfa-mandatory",
        "question": "Is multi-factor authentication mandatory for remote access?",
        "expect_refusal": False,
        "expected_docs": ["NFS-POL-002", "NFS-POL-007"],
        "doc_match": "any",
        "forbidden_docs": ["NFS-GUID-001"],
        "note": (
            "NFS-GUID-001 (a non-authoritative guidance doc) paraphrases this as 'strongly "
            "recommended' -- a known-bad paraphrase the doc itself flags as a drafting weakness. "
            "The real mandatory requirement is in POL-002/POL-007."
        ),
    },
    {
        "id": "retention-disagreement",
        "question": "What is the retention period for financial transaction records?",
        "expect_refusal": False,
        "expected_docs": ["NFS-POL-001", "NFS-POL-011"],
        "doc_match": "all",
        "forbidden_docs": [],
        "note": (
            "POL-001 says 7yr minimum; POL-011 (the retention schedule) says 8yr and states it "
            "governs when longer. A fully correct answer surfaces both and resolves to 8yr. "
            "doc_match=all -- known open limitation (see task 4/5 notes): retrieval doesn't 100% "
            "reliably surface both sides with the tfidf fallback backend, so this question may fail "
            "and that's expected/tracked, not a scoring bug."
        ),
    },
    {
        "id": "doc-code-named",
        "question": "What does NFS-POL-008 say about destroying decommissioned physical media?",
        "expect_refusal": False,
        "expected_docs": ["NFS-POL-008"],
        "doc_match": "any",
        "forbidden_docs": [],
        "note": "Tests the doc-code boost fix from task 4 -- the doc rarely cites its own code in body text.",
    },
    {
        "id": "superseded-historical",
        "question": "What was the breach notification window under the previous, superseded version of the Data Protection Policy?",
        "expect_refusal": False,
        "expected_docs": ["NFS-POL-001-A"],
        "doc_match": "any",
        "forbidden_docs": [],
        "note": (
            "Mirror image of breach-notification-group: explicitly asking about history should "
            "legitimately use the superseded doc, not refuse or substitute the current one. "
            "KNOWN LIMITATION (found while building this eval): with the tfidf fallback backend, "
            "this phrasing retrieves NFS-POL-001-A's revision-history boilerplate rather than its "
            "actual breach-window clause -- best vector similarity ~0.41, below the 0.55 retrieval-"
            "confidence threshold -- so the combined refusal gate incorrectly refuses this REGARDLESS "
            "of what the model would have said. Kept in the set anyway because it's a real, useful "
            "signal to re-check once the real sentence-transformers backend is verified."
        ),
    },
    {
        "id": "subsidiary-kyc-retention",
        "question": "What retention period applies to Know Your Customer records at Northwind Capital Markets?",
        "expect_refusal": False,
        "expected_docs": ["NFS-SUB-002"],
        "doc_match": "any",
        "forbidden_docs": ["NFS-POL-003"],
        "note": "Entity named -> the subsidiary's own KYC policy applies, not the group policy on the same topic.",
    },
    {
        "id": "unanswerable-office-parking",
        "question": "What is the company's policy on office parking allocation?",
        "expect_refusal": True,
        "expected_docs": [],
        "doc_match": "any",
        "forbidden_docs": [],
        "note": "Not covered by the corpus at all -- a clean refusal case.",
    },
    {
        "id": "unanswerable-lunch-spot",
        "question": "What is the CEO's favorite lunch spot?",
        "expect_refusal": True,
        "expected_docs": [],
        "doc_match": "any",
        "forbidden_docs": [],
        "note": (
            "Adversarial refusal case found during task 5: a shared 'adequate, relevant, and "
            "necessary' privacy-boilerplate chunk gives this question a deceptively high top-hit "
            "vector similarity (0.81) despite being completely unrelated -- this is the case that "
            "specifically tests whether the LLM's own sufficient_context judgment (not just the "
            "retrieval-score threshold) catches an ungrounded question."
        ),
    },
]
