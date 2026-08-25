"""Unit tests for the hybrid reranker (semantic + keyword + path + noise).

Run from backend/: python -m tests.test_reranker
"""

from __future__ import annotations

import unittest

from app.rag.retriever import (
    NOISE_IRRELEVANT_EXTRA_PENALTY,
    NOISE_PENALTY,
    SOURCE_BONUS,
    _Candidate,
    question_tokens,
    rerank,
)


def candidate(file_path: str, content: str, similarity: float) -> _Candidate:
    return _Candidate(
        content=content, file_path=file_path, start_line=1, end_line=10,
        similarity=similarity,
    )


class QuestionTokenTests(unittest.TestCase):
    def test_stopwords_and_short_tokens_dropped(self) -> None:
        tokens = question_tokens("Explain the project data flow?")
        self.assertEqual(tokens, ["data", "flow"])

    def test_domain_words_survive(self) -> None:
        self.assertIn("jwt", question_tokens("Where is JWT validation?"))
        self.assertIn("login", question_tokens("Where does login API get called?"))


class MinMaxTests(unittest.TestCase):
    def test_flat_positive_scores_get_full_credit(self) -> None:
        from app.rag.retriever import _minmax

        self.assertEqual(_minmax([0.5, 0.5]), [1.0, 1.0])

    def test_flat_zero_scores_stay_zero(self) -> None:
        from app.rag.retriever import _minmax

        self.assertEqual(_minmax([0.0, 0.0]), [0.0, 0.0])


class RerankerTests(unittest.TestCase):
    QUESTION = "Explain the project data flow"

    def test_production_source_outranks_res_xml_noise(self) -> None:
        # XML has a higher raw semantic score (lexical accident on "data")
        # but sits under res/ (noise penalty, no keyword hits).
        xml = candidate(
            "app/src/main/res/xml/data_extraction_rules.xml",
            "<data-extraction-rules>\n  <include domain=\"file\"/>\n</data-extraction-rules>",
            similarity=0.1414,
        )
        activity = candidate(
            "app/src/main/java/com/lumiq/app/MainActivity.kt",
            "class MainActivity : ComponentActivity() {\n"
            "  // entry point wiring view model data flow via AppModule\n"
            "}",
            similarity=0.0583,
        )
        ranked = rerank([xml, activity], self.QUESTION)
        self.assertEqual(ranked[0].file_path, activity.file_path)
        self.assertGreater(ranked[0].score, ranked[1].score)

    def test_production_source_outranks_test_boilerplate(self) -> None:
        test = candidate(
            "app/src/androidTest/java/ExampleInstrumentedTest.kt",
            "class ExampleInstrumentedTest { fun useAppContext() {} }",
            similarity=0.0994,
        )
        module = candidate(
            "app/src/main/java/com/lumiq/app/app/di/AppModule.kt",
            "@Module class AppModule { fun provideDataFlowRepository(): Repository }",
            similarity=0.0733,
        )
        ranked = rerank([test, module], self.QUESTION)
        self.assertEqual(ranked[0].file_path, module.file_path)

    def test_path_tokens_boost_matching_file(self) -> None:
        auth = candidate(
            "src/auth/authService.ts",
            "export const session = createSession();",
            similarity=0.20,
        )
        other = candidate(
            "src/util/math.ts",
            "export const session = createSession();",  # identical content
            similarity=0.20,
        )
        ranked = rerank([auth, other], "where is auth implemented?")
        self.assertEqual(ranked[0].file_path, auth.file_path)

    def test_noise_penalty_applied_to_resource_paths(self) -> None:
        # Identical sims/keywords/path-credit, neither under src/lib: only
        # the base noise penalty separates them (content has keyword hits,
        # so no extra penalty).
        noisy = candidate(
            "res/xml/backup_rules.xml",
            "<data-extraction-rules/> data flow",
            similarity=0.5,
        )
        clean = candidate(
            "components/App.py",
            "data flow pipeline",
            similarity=0.5,
        )
        ranked = rerank([noisy, clean], self.QUESTION)
        self.assertAlmostEqual(
            ranked[0].score - ranked[1].score, NOISE_PENALTY, places=4
        )

    def test_production_source_tree_gets_structural_bonus(self) -> None:
        inside_src = candidate(
            "app/src/main/java/App.kt",
            "nothing relevant here",
            similarity=0.3,
        )
        outside_src = candidate(
            "docs/generated/App.kt",  # noise-flagged via generated/
            "nothing relevant here",
            similarity=0.3,
        )
        ranked = rerank([inside_src, outside_src], self.QUESTION)
        expected_gap = round(SOURCE_BONUS + NOISE_PENALTY + NOISE_IRRELEVANT_EXTRA_PENALTY, 4)
        self.assertAlmostEqual(
            ranked[0].score - ranked[1].score, expected_gap, places=4
        )
        self.assertEqual(ranked[0].file_path, inside_src.file_path)

    def test_irrelevant_boilerplate_gets_extra_penalty(self) -> None:
        # Noise-path file sharing no tokens with the question is demoted
        # harder than a noise file that at least matches keywords.
        boilerplate = candidate(
            "res/values/strings.xml",
            "<resources><string name=\"app_name\">Lumiq</string></resources>",
            similarity=0.5,
        )
        matching_noise = candidate(
            "res/xml/backup_rules.xml",
            "handles data flow backup rules",
            similarity=0.5,
        )
        ranked = rerank([boilerplate, matching_noise], self.QUESTION)
        self.assertEqual(ranked[0].file_path, matching_noise.file_path)
        expected_boilerplate = round(0.55 - NOISE_PENALTY - NOISE_IRRELEVANT_EXTRA_PENALTY, 4)
        self.assertEqual(
            next(r for r in ranked if r.file_path == boilerplate.file_path).score,
            expected_boilerplate,
        )

    def test_keyword_hits_break_semantic_ties(self) -> None:
        rich = candidate("a.py", "the payment gateway flow retries on failure", 0.30)
        empty = candidate("b.py", "print('hello')", 0.30)
        ranked = rerank([rich, empty], "how does the payment retry work?")
        self.assertEqual(ranked[0].file_path, rich.file_path)

    def test_contract_fields_preserved(self) -> None:
        chunk = rerank(
            [candidate("src/x.ts", "alpha beta", 0.4)], "alpha"
        )[0]
        self.assertEqual(chunk.file_path, "src/x.ts")
        self.assertEqual(chunk.start_line, 1)
        self.assertEqual(chunk.end_line, 10)
        self.assertIsInstance(chunk.score, float)

    def test_empty_candidates_return_empty(self) -> None:
        self.assertEqual(rerank([], self.QUESTION), [])


if __name__ == "__main__":
    unittest.main()
