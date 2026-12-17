from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
APP_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import hash_password
from app.config import APPROVED_NER_TAGS
from app.database import Base, get_db
from app.main import app
from app.models import Sentence, Token, User
from scripts.ingest_db import compute_equal_slices
from scripts.tokenize_raw_ner import clean_sentence_text, tokenize_sentence


class TestSanskritNerPortal(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp_dir.name) / "test_ner.db"
        cls.engine = create_engine(
            f"sqlite:///{cls.db_path}",
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(cls.engine, "connect")
        def _pragma(conn, _rec):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.close()

        cls.TestingSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=cls.engine, future=True
        )

        def override_get_db():
            db = cls.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        app.dependency_overrides.clear()
        cls.engine.dispose()
        cls.tmp_dir.cleanup()

    def setUp(self) -> None:
        Base.metadata.drop_all(bind=self.engine)
        Base.metadata.create_all(bind=self.engine)
        self._seed_test_corpus()

    def _seed_test_corpus(self) -> None:
        """Seed 14 Sanskrit sentences (2 per user across 7 users) + 1 admin."""
        sample_texts = [
            "नरेन्द्रमोदी दिल्लीनगरे अद्य प्रातः नववादने भाषणम् अकरोत्।",
            "भारतसर्वकारस्य वित्तमन्त्रालयेन ९८.२% लक्ष्यं प्राप्तम्।",
            "गङ्गानदी हिमालयात् प्रवहति।",
            "अन्ताराष्ट्रिय-योग-दिवसः जूनमासस्य २१ दिनाङ्के आचर्यते।",
            "रिलायन्स् संस्था १०० कोटि-रूप्यकाणि व्ययीकरिष्यति।",
            "प्रसार-भारत्या २०१४ वर्षे योजना आरब्धा।",
            "क्रीडाज्वरे छात्राणां मतिः वर्तते।",
            "विराटकोहली मुम्बईनगरे क्रीडति।",
            "संसद्-भवने प्रातः एकादशवादने बैठकं भविष्यति।",
            "विश्व-स्वास्थ्य-सङ्गठनेन नूतनः प्रतिवेदनः प्रकाशितः।",
            "कावेरीनद्याः जलं तमिळनाडुराज्ये प्रवहति।",
            "प्रजातन्त्रदिवस-समारोहे २५% जनाः उपस्थिताः आसन्।",
            "टाटा-संस्थया ५०० डॉलर-धनराशिः प्रदत्ता।",
            "अस्याः उपयोगेन छात्राणां ज्ञानं वर्धते।",
        ]

        db = self.TestingSessionLocal()
        try:
            slices = compute_equal_slices(len(sample_texts), num_users=7)
            for idx, (start_pos, end_pos) in enumerate(slices, start=1):
                db.add(
                    User(
                        username=f"user{idx}",
                        email=f"user{idx}@sanskritner.local",
                        display_name=f"Expert {idx}",
                        password_hash=hash_password("pass1234"),
                        role="annotator",
                        assigned_range_start=start_pos,
                        assigned_range_end=end_pos,
                    )
                )
            db.add(
                User(
                    username="admin",
                    email="admin@sanskritner.local",
                    display_name="Admin",
                    password_hash=hash_password("admin1234"),
                    role="admin",
                    assigned_range_start=None,
                    assigned_range_end=None,
                )
            )
            db.commit()

            for pos, text in enumerate(sample_texts, start=1):
                tokens = tokenize_sentence(text)
                sent = Sentence(
                    sentence_position=pos,
                    doc_id=str((pos + 1) // 2),
                    sentence_id=str((pos % 2) + 1),
                    annotation_id=f"{(pos + 1) // 2}_{(pos % 2) + 1}_{pos}",
                    sentence_text=clean_sentence_text(text),
                    token_count=len(tokens),
                    annotation_status="pending",
                )
                db.add(sent)
                db.flush()
                for tok in tokens:
                    db.add(
                        Token(
                            sentence_ref_id=sent.id,
                            token_id=tok["token_id"],
                            token=tok["token"],
                            ner_hint=tok["ner_hint"],
                            gold_ner_tag=None,
                        )
                    )
            db.commit()
        finally:
            db.close()

    def _login(self, username: str, password: str = "pass1234") -> str:
        res = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["access_token"]

    def _auth(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_shared_ner_tags_consistency(self) -> None:
        expected = {"PER", "ORG", "LOC", "GPE", "DATE", "TIME", "EVENT", "MONEY", "PERCENT", "O"}
        self.assertEqual(set(APPROVED_NER_TAGS), expected)
        self.assertEqual(len(APPROVED_NER_TAGS), 10)

        shared = json.loads((APP_ROOT / "shared" / "ner_tags.json").read_text(encoding="utf-8"))
        backend_copy = json.loads((BACKEND_DIR / "app" / "ner_tags.json").read_text(encoding="utf-8"))
        frontend_copy = json.loads(
            (APP_ROOT / "frontend" / "src" / "config" / "nerTags.json").read_text(encoding="utf-8")
        )
        self.assertEqual(shared, backend_copy)
        self.assertEqual(shared, frontend_copy)

    def test_tokenizer_separates_punctuation_and_preserves_devanagari(self) -> None:
        sent = "च।भारत-चीन-रशिय (२०%) स: ९८.२% वर्तते।"
        tokens = tokenize_sentence(sent)
        surfaces = [t["token"] for t in tokens]
        self.assertEqual(
            surfaces,
            ["च", "।", "भारत-चीन-रशिय", "(", "२०%", ")", "स", ":", "९८.२%", "वर्तते", "।"],
        )
        hints = {t["token"]: t["ner_hint"] for t in tokens}
        self.assertEqual(hints["२०%"], "PERCENT")
        self.assertEqual(hints["९८.२%"], "PERCENT")

    def test_all_10_ner_tags_save_and_export(self) -> None:
        u1_tok = self._login("user1")
        admin_tok = self._login("admin", "admin1234")

        # User 1 has sentences 1 and 2 (at least 10+ tokens combined)
        s1 = self.client.get("/api/dataset/sentences/next", headers=self._auth(u1_tok)).json()
        s1_tags = [
            "PER", "GPE", "DATE", "TIME", "EVENT", "O", "O", "O"
        ]
        payload_1 = {
            "tokens": [
                {
                    "token_id": tok["token_id"],
                    "gold_ner_tag": s1_tags[i] if i < len(s1_tags) else "O",
                }
                for i, tok in enumerate(s1["tokens"])
            ],
            "annotation_note": "Sentence 1 entity check",
        }
        v1 = self.client.post(
            f"/api/annotations/{s1['annotation_id']}/verify",
            json=payload_1,
            headers=self._auth(u1_tok),
        )
        self.assertEqual(v1.status_code, 200, v1.text)
        self.assertEqual(v1.json()["annotation_status"], "verified")

        s2 = self.client.get("/api/dataset/sentences/next", headers=self._auth(u1_tok)).json()
        s2_tags = ["LOC", "ORG", "PERCENT", "MONEY", "O", "O"]
        payload_2 = {
            "tokens": [
                {
                    "token_id": tok["token_id"],
                    "gold_ner_tag": s2_tags[i] if i < len(s2_tags) else "O",
                }
                for i, tok in enumerate(s2["tokens"])
            ],
            "annotation_note": "Sentence 2 remaining entity tags",
        }
        v2 = self.client.post(
            f"/api/annotations/{s2['annotation_id']}/verify",
            json=payload_2,
            headers=self._auth(u1_tok),
        )
        self.assertEqual(v2.status_code, 200, v2.text)

        # Non-admin export must be rejected (both CSV and CoNLL)
        forbidden_exp = self.client.get("/api/export/verified.csv", headers=self._auth(u1_tok))
        self.assertEqual(forbidden_exp.status_code, 403)
        forbidden_conll = self.client.get("/api/export/verified.conll", headers=self._auth(u1_tok))
        self.assertEqual(forbidden_conll.status_code, 403)

        # Admin CSV export preserves Devanagari and all 10 tags
        exp_res = self.client.get(
            "/api/export/verified.csv?workspace=user1",
            headers=self._auth(admin_tok),
        )
        self.assertEqual(exp_res.status_code, 200)
        raw_text = exp_res.content.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(raw_text)))
        exported_tags = {r["gold_ner_tag"] for r in rows}
        self.assertEqual(exported_tags, set(APPROVED_NER_TAGS))
        self.assertTrue(any("नरेन्द्रमोदी" in r["token"] for r in rows))
        self.assertEqual(rows[0]["verified_by"], "user1")

        # Admin CoNLL export
        conll_res = self.client.get(
            "/api/export/verified.conll?workspace=all",
            headers=self._auth(admin_tok),
        )
        self.assertEqual(conll_res.status_code, 200)
        self.assertIn("नरेन्द्रमोदी\tPER", conll_res.text)

    def test_draft_and_atomic_verify_rollback(self) -> None:
        u2_tok = self._login("user2")
        s = self.client.get("/api/dataset/sentences/next", headers=self._auth(u2_tok)).json()
        aid = s["annotation_id"]

        # Save partial draft
        draft_payload = {
            "tokens": [
                {"token_id": 1, "gold_ner_tag": "LOC"},
                {"token_id": 2, "gold_ner_tag": None},
            ],
            "annotation_note": "Partial draft note",
        }
        d_res = self.client.post(
            f"/api/annotations/{aid}/draft",
            json=draft_payload,
            headers=self._auth(u2_tok),
        )
        self.assertEqual(d_res.status_code, 200)
        self.assertEqual(d_res.json()["annotation_status"], "in_progress")
        self.assertEqual(d_res.json()["tokens"][0]["gold_ner_tag"], "LOC")

        # Attempt verify with missing/unassigned tag -> 400 and full rollback
        bad_payload = {
            "tokens": [
                {"token_id": tok["token_id"], "gold_ner_tag": "PER" if i == 0 else None}
                for i, tok in enumerate(s["tokens"])
            ]
        }
        bad_res = self.client.post(
            f"/api/annotations/{aid}/verify",
            json=bad_payload,
            headers=self._auth(u2_tok),
        )
        self.assertEqual(bad_res.status_code, 400)

        # Attempt verify with invalid tag -> 400 and full rollback
        invalid_payload = {
            "tokens": [
                {"token_id": tok["token_id"], "gold_ner_tag": "INVALID_TAG" if i == 0 else "O"}
                for i, tok in enumerate(s["tokens"])
            ]
        }
        inv_res = self.client.post(
            f"/api/annotations/{aid}/verify",
            json=invalid_payload,
            headers=self._auth(u2_tok),
        )
        self.assertEqual(inv_res.status_code, 400)

        # Confirm rollback preserved draft state ('LOC' on token 1, status still 'in_progress')
        after = self.client.get("/api/dataset/sentences/next", headers=self._auth(u2_tok)).json()
        self.assertEqual(after["annotation_id"], aid)
        self.assertEqual(after["annotation_status"], "in_progress")
        self.assertEqual(after["tokens"][0]["gold_ner_tag"], "LOC")

    def test_skip_queue_resume_and_strict_completion(self) -> None:
        u3_tok = self._login("user3")
        s1 = self.client.get("/api/dataset/sentences/next", headers=self._auth(u3_tok)).json()
        aid1 = s1["annotation_id"]

        # Skip s1 with partial draft preserved
        skip_payload = {
            "tokens": [{"token_id": 1, "gold_ner_tag": "ORG"}],
            "annotation_note": "Need context check",
        }
        skip_res = self.client.post(
            f"/api/annotations/{aid1}/skip",
            json=skip_payload,
            headers=self._auth(u3_tok),
        )
        self.assertEqual(skip_res.status_code, 200)
        s2 = skip_res.json()["next_sentence"]
        self.assertIsNotNone(s2)
        self.assertNotEqual(s2["annotation_id"], aid1)

        # Skipped queue lists aid1 only
        q_res = self.client.get("/api/annotations/skipped", headers=self._auth(u3_tok))
        self.assertEqual(q_res.status_code, 200)
        self.assertEqual(len(q_res.json()), 1)
        self.assertEqual(q_res.json()[0]["annotation_id"], aid1)
        self.assertEqual(q_res.json()[0]["assigned_tag_count"], 1)

        # Verify s2; workspace must NOT be completed while s1 is skipped
        v2_payload = {
            "tokens": [{"token_id": t["token_id"], "gold_ner_tag": "O"} for t in s2["tokens"]]
        }
        self.assertEqual(
            self.client.post(
                f"/api/annotations/{s2['annotation_id']}/verify",
                json=v2_payload,
                headers=self._auth(u3_tok),
            ).status_code,
            200,
        )

        stats_mid = self.client.get("/api/dataset/stats", headers=self._auth(u3_tok)).json()
        self.assertFalse(stats_mid["is_completed"])
        self.assertEqual(stats_mid["skipped_sentences"], 1)

        # Second pass: next returns skipped s1 rather than 404 COMPLETED
        second_pass = self.client.get("/api/dataset/sentences/next", headers=self._auth(u3_tok))
        self.assertEqual(second_pass.status_code, 200)
        self.assertEqual(second_pass.json()["annotation_id"], aid1)

        # Resume s1 explicitly
        resumed = self.client.post(
            f"/api/annotations/{aid1}/resume", headers=self._auth(u3_tok)
        )
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(resumed.json()["annotation_status"], "in_progress")
        self.assertEqual(resumed.json()["tokens"][0]["gold_ner_tag"], "ORG")

        # Verify s1
        v1_payload = {
            "tokens": [
                {"token_id": t["token_id"], "gold_ner_tag": "ORG" if t["token_id"] == 1 else "O"}
                for t in resumed.json()["tokens"]
            ]
        }
        self.assertEqual(
            self.client.post(
                f"/api/annotations/{aid1}/verify",
                json=v1_payload,
                headers=self._auth(u3_tok),
            ).status_code,
            200,
        )

        # Now 404 COMPLETED and stats.is_completed == True
        done_next = self.client.get("/api/dataset/sentences/next", headers=self._auth(u3_tok))
        self.assertEqual(done_next.status_code, 404)
        self.assertTrue(done_next.json()["detail"].startswith("COMPLETED:"))

        stats_done = self.client.get("/api/dataset/stats", headers=self._auth(u3_tok)).json()
        self.assertTrue(stats_done["is_completed"])
        self.assertEqual(stats_done["verified_sentences"], 2)
        self.assertEqual(stats_done["skipped_sentences"], 0)

    def test_cross_workspace_isolation_all_7_users(self) -> None:
        tokens = {f"user{i}": self._login(f"user{i}") for i in range(1, 8)}

        # Collect each user's first sentence annotation_id
        own_sentences = {}
        for uname, tok in tokens.items():
            res = self.client.get("/api/dataset/sentences/next", headers=self._auth(tok))
            self.assertEqual(res.status_code, 200)
            own_sentences[uname] = res.json()

        # Verify every user is strictly blocked from every other user's workspace & mutations
        for actor, actor_tok in tokens.items():
            for target, target_sent in own_sentences.items():
                if actor == target:
                    continue

                # Querying another workspace stats/next/skipped -> 403
                self.assertEqual(
                    self.client.get(
                        f"/api/dataset/stats?workspace={target}",
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(
                        f"/api/dataset/sentences/next?workspace={target}",
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(
                        f"/api/annotations/skipped?workspace={target}",
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )

                # Mutating another user's sentence -> 403
                aid = target_sent["annotation_id"]
                payload = {
                    "tokens": [
                        {"token_id": t["token_id"], "gold_ner_tag": "O"}
                        for t in target_sent["tokens"]
                    ]
                }
                self.assertEqual(
                    self.client.post(
                        f"/api/annotations/{aid}/draft",
                        json=payload,
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(
                        f"/api/annotations/{aid}/verify",
                        json=payload,
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(
                        f"/api/annotations/{aid}/skip",
                        json=payload,
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.post(
                        f"/api/annotations/{aid}/resume",
                        headers=self._auth(actor_tok),
                    ).status_code,
                    403,
                )


if __name__ == "__main__":
    unittest.main()
