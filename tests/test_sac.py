#!/usr/bin/env python3
"""Tests for System Architecture Capture."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from sac_common import (  # noqa: E402
    append_log,
    CATALOGS,
    dump_frontmatter,
    ensure_bundle,
    iter_concepts,
    parse_frontmatter,
    refresh_catalog_index,
    resolve_knowledge_root,
    slugify,
    scrub_text,
    write_concept,
)
from sac_scan_packages import scan_packages  # noqa: E402
from sac_scan_containers import scan_containers  # noqa: E402
from sac_scan_iac import scan_iac  # noqa: E402
from sac_scan_k8s import scan_k8s  # noqa: E402
from sac_scan_cicd import scan_cicd  # noqa: E402
from sac_scan_identity import scan_identity  # noqa: E402
from sac_scan import full_scan  # noqa: E402
from sac_capture import capture_scan  # noqa: E402
from sac_graph import load_graph, mermaid  # noqa: E402
from sac_blast_radius import blast_radius  # noqa: E402
from sac_validate import validate_bundle  # noqa: E402
from sac_search import search  # noqa: E402
from sac_pack import (  # noqa: E402
    PackBudgetError,
    finalize_markdown,
    finalize_summary,
    main as pack_main,
    pack,
    render_summary,
)
from sac_orchestrate import orchestrate  # noqa: E402
from sac_plan import (  # noqa: E402
    build_plan,
    load_plan,
    mark_checklist,
    write_plan,
)
from sac_ingest_wiki import ingest_dir  # noqa: E402
from sac_ingest_tickets import ingest_tickets  # noqa: E402


FIXTURE = ROOT / "tests" / "fixtures" / "demo-repo"
SAMPLE = ROOT / "sample-knowledge"
AUTHOR = "claude-code/lumenfield-detector"


class TestSlugify(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Order Service"), "order-service")

    def test_empty(self):
        self.assertEqual(slugify("???"), "untitled")


class TestScrub(unittest.TestCase):
    def test_aws_key(self):
        clean, labels = scrub_text("key=AKIAIOSFODNN7EXAMPLE")
        self.assertIn("[REDACTED_AWS_KEY]", clean)
        self.assertTrue(labels)


class TestScanners(unittest.TestCase):
    def test_packages(self):
        pkgs = scan_packages(FIXTURE)
        names = {p["name"] for p in pkgs}
        self.assertTrue(any("@northstar" in n or "order-service" in n for n in names))
        self.assertTrue(any(p["ecosystem"] in ("npm", "maven") for p in pkgs))

    def test_containers(self):
        data = scan_containers(FIXTURE)
        self.assertGreaterEqual(len(data["images"]), 1)

    def test_iac(self):
        stacks = scan_iac(FIXTURE)
        tools = {s["tool"] for s in stacks}
        self.assertIn("terraform", tools)
        self.assertIn("helm", tools)

    def test_k8s(self):
        docs = scan_k8s(FIXTURE)
        kinds = {d["kind"] for d in docs}
        self.assertIn("Deployment", kinds)

    def test_cicd(self):
        pipes = scan_cicd(FIXTURE)
        self.assertTrue(any(p["platform"] == "github-actions" for p in pipes))

    def test_identity(self):
        data = scan_identity(FIXTURE)
        providers = {p["provider"] for p in data["identity_providers"]}
        self.assertIn("auth0", providers)


class TestCaptureAndGraph(unittest.TestCase):
    def test_capture_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "knowledge"
            ensure_bundle(bundle, "Test System")
            scan = full_scan(FIXTURE)
            stats = capture_scan(bundle, scan, system_name="Test System", author=AUTHOR)
            self.assertGreater(stats["created"] + stats["updated"], 0)
            g = load_graph(bundle)
            self.assertGreater(g["node_count"], 3)
            m = mermaid(g)
            self.assertIn("flowchart", m)
            v = validate_bundle(bundle)
            self.assertTrue(v["ok"], v["issues"][:5])


class TestSampleKnowledge(unittest.TestCase):
    def test_sample_valid(self):
        v = validate_bundle(SAMPLE)
        self.assertGreaterEqual(v["node_count"], 20)
        self.assertGreaterEqual(v["edge_count"], 20)
        self.assertEqual(v["errors"], 0, v["issues"])

    def test_sample_search(self):
        r = search(SAMPLE, "payment kafka")
        self.assertGreater(r["count"], 0)

    def test_sample_pack(self):
        p = pack(SAMPLE, "services/order-service.md", hops=2)
        self.assertGreaterEqual(p["node_count"], 3)
        self.assertIn("flowchart", p["mermaid"])
        self.assertGreaterEqual(len(p.get("edges") or []), 1)
        md, meta = finalize_markdown(p)
        self.assertEqual(meta["window"], 128000)
        self.assertEqual(meta["budget"], 32000)
        self.assertLessEqual(meta["tokens"], meta["budget"])
        self.assertIn("Coordinates checkout", md)
        for c in p["concepts"]:
            if c.get("path") != p["start"]:
                self.assertFalse((c.get("body") or "").strip())

    def test_sample_pack_summary(self):
        p = pack(SAMPLE, "services/order-service.md", hops=2)
        text, meta = finalize_summary(p)
        self.assertLessEqual(meta["tokens"], meta["budget"])
        self.assertIn("Pack summary:", text)
        self.assertIn("/services/order-service.md", text)
        self.assertIn("hops=2", text)
        self.assertRegex(text, r"Engine: (rg|scan)")
        self.assertNotIn("```mermaid", text)
        self.assertNotIn("flowchart", text)
        self.assertNotIn("# Order Service", text)
        for c in p["concepts"]:
            body = (c.get("body") or "").strip()
            if body:
                self.assertNotIn(body.split("\n", 1)[0], text)

    def test_blast_radius(self):
        g = load_graph(SAMPLE)
        br = blast_radius(g, "/services/order-service.md", hops=2)
        self.assertGreater(br["impacted_count"], 0)



class TestPackTokenBudget(unittest.TestCase):
    def test_bodies_off_unless_root(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            services = tmp / "services"
            services.mkdir()
            (tmp / "index.md").write_text(
                '---\nokf_version: "0.2"\ntitle: t\n---\n', encoding="utf-8"
            )
            (services / "root.md").write_text(
                "---\ntype: Service\ntitle: Lumenfield Root\n"
                "links:\n  - target: /services/neighbor.md\n    rel: calls\n"
                "---\n# Lumenfield Root\n\nROOT_BODY_MARKER secret-of-root\n",
                encoding="utf-8",
            )
            (services / "neighbor.md").write_text(
                "---\ntype: Service\ntitle: Neighbor\n"
                "description: neighbor-frontmatter-only\n---\n"
                "# Neighbor\n\nNEIGHBOR_BODY_MARKER must-not-pack\n",
                encoding="utf-8",
            )
            result = pack(tmp, "services/root.md", hops=1, max_nodes=8)
            md, _meta = finalize_markdown(result)
            self.assertIn("ROOT_BODY_MARKER", md)
            self.assertNotIn("NEIGHBOR_BODY_MARKER", md)
            self.assertIn("neighbor-frontmatter-only", md)
        finally:
            shutil.rmtree(tmp)

    def test_over_budget_fails_closed(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            services = tmp / "services"
            services.mkdir()
            (tmp / "index.md").write_text(
                '---\nokf_version: "0.2"\ntitle: t\n---\n', encoding="utf-8"
            )
            fat = "# Fat Root\n\n" + ("word " * 400)
            (services / "fat.md").write_text(
                "---\ntype: Service\ntitle: Fat Root\n---\n" + fat,
                encoding="utf-8",
            )
            result = pack(tmp, "services/fat.md", hops=0, max_nodes=1)
            with self.assertRaises(PackBudgetError) as ctx:
                finalize_markdown(result, max_tokens=20)
            self.assertGreater(ctx.exception.tokens, ctx.exception.budget)
            self.assertEqual(ctx.exception.budget, 20)
            out = tmp / "should-not-exist.md"
            rc = pack_main(
                [
                    "services/fat.md",
                    "--repo",
                    str(tmp),
                    "--bundle",
                    str(tmp),
                    "--max-nodes",
                    "1",
                    "--hops",
                    "0",
                    "--max-tokens",
                    "20",
                    "--write",
                    str(out),
                    "--json",
                ]
            )
            self.assertNotEqual(rc, 0)
            self.assertFalse(out.exists())
        finally:
            shutil.rmtree(tmp)

    def test_summary_bodies_off_including_root(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            services = tmp / "services"
            services.mkdir()
            (tmp / "index.md").write_text(
                '---\nokf_version: "0.2"\ntitle: t\n---\n', encoding="utf-8"
            )
            (services / "root.md").write_text(
                "---\ntype: Service\ntitle: Lumenfield Root\n"
                "description: root-frontmatter-only\n"
                "links:\n  - target: /services/neighbor.md\n    rel: calls\n"
                "---\n# Lumenfield Root\n\nROOT_BODY_MARKER secret-of-root\n",
                encoding="utf-8",
            )
            (services / "neighbor.md").write_text(
                "---\ntype: Service\ntitle: Neighbor\n"
                "description: neighbor-frontmatter-only\n---\n"
                "# Neighbor\n\nNEIGHBOR_BODY_MARKER must-not-pack\n",
                encoding="utf-8",
            )
            result = pack(tmp, "services/root.md", hops=1, max_nodes=8)
            text = render_summary(result, tokens=12, budget=32000)
            self.assertIn("Lumenfield Root", text)
            self.assertIn("root-frontmatter-only", text)
            self.assertIn("neighbor-frontmatter-only", text)
            self.assertIn("`/services/root.md`", text)
            self.assertIn("—[calls]→", text)
            self.assertNotIn("ROOT_BODY_MARKER", text)
            self.assertNotIn("NEIGHBOR_BODY_MARKER", text)
            self.assertNotIn("```mermaid", text)
            self.assertIn("tokens=12/32000", text)
        finally:
            shutil.rmtree(tmp)

    def test_summary_over_budget_fails_closed(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            services = tmp / "services"
            services.mkdir()
            (tmp / "index.md").write_text(
                '---\nokf_version: "0.2"\ntitle: t\n---\n', encoding="utf-8"
            )
            (services / "root.md").write_text(
                "---\ntype: Service\ntitle: Lumenfield Root\n"
                "description: compact-summary-seed\n---\n# Root\n",
                encoding="utf-8",
            )
            result = pack(tmp, "services/root.md", hops=0, max_nodes=1)
            with self.assertRaises(PackBudgetError) as ctx:
                finalize_summary(result, max_tokens=8)
            self.assertGreater(ctx.exception.tokens, ctx.exception.budget)
            self.assertEqual(ctx.exception.budget, 8)
            out = tmp / "should-not-exist.md"
            rc = pack_main(
                [
                    "services/root.md",
                    "--repo",
                    str(tmp),
                    "--bundle",
                    str(tmp),
                    "--max-nodes",
                    "1",
                    "--hops",
                    "0",
                    "--max-tokens",
                    "8",
                    "--summary",
                    "--write",
                    str(out),
                    "--json",
                ]
            )
            self.assertNotEqual(rc, 0)
            self.assertFalse(out.exists())
        finally:
            shutil.rmtree(tmp)

    def test_summary_json_strips_bodies_and_mermaid(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            services = tmp / "services"
            services.mkdir()
            (tmp / "index.md").write_text(
                '---\nokf_version: "0.2"\ntitle: t\n---\n', encoding="utf-8"
            )
            (services / "root.md").write_text(
                "---\ntype: Service\ntitle: Lumenfield Root\n"
                "description: json-summary-seed\n---\n"
                "# Lumenfield Root\n\nROOT_BODY_MARKER keep-off\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = pack_main(
                    [
                        "services/root.md",
                        "--repo",
                        str(tmp),
                        "--bundle",
                        str(tmp),
                        "--tiny",
                        "--summary",
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertIn("Pack summary:", data.get("summary") or "")
            self.assertEqual(data.get("mermaid"), "")
            for c in data.get("concepts") or []:
                self.assertFalse((c.get("body") or "").strip())
            self.assertTrue(data.get("edges") == [] or isinstance(data.get("edges"), list))
        finally:
            shutil.rmtree(tmp)

    def test_summary_rejects_mermaid_combo(self):
        rc = pack_main(
            [
                "services/order-service.md",
                "--repo",
                str(SAMPLE),
                "--bundle",
                str(SAMPLE),
                "--summary",
                "--mermaid",
            ]
        )
        self.assertEqual(rc, 2)

    def test_summary_cli_sample(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = pack_main(
                [
                    "services/order-service.md",
                    "--repo",
                    str(SAMPLE),
                    "--bundle",
                    str(SAMPLE),
                    "--tiny",
                    "--summary",
                ]
            )
        text = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("# Pack summary:", text)
        self.assertIn("Pack: hops=1", text)
        self.assertNotIn("```mermaid", text)
        self.assertNotIn("ROOT_BODY_MARKER", text)


class TestOrchestrate(unittest.TestCase):
    def test_orchestrate_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            host = Path(td)
            result = orchestrate(
                host,
                [FIXTURE],
                system_name="Fixture System",
                bundle_name="knowledge",
                wiki=ROOT / "tests" / "fixtures" / "wiki",
                tickets=ROOT / "tests" / "fixtures" / "tickets.json",
                author=AUTHOR,
            )
            self.assertTrue(result["validation"]["ok"] or result["graph"]["node_count"] > 0)
            self.assertGreater(result["graph"]["node_count"], 5)
            self.assertIn("plan", result)
            area_ids = {a["id"] for a in result["plan"]["focus_areas"]}
            self.assertIn("packages", area_ids)
            plan_md = Path(result["bundle"]) / ".sac" / "re-plan.md"
            self.assertTrue(plan_md.is_file())
            # Operational plan files are not OKF concepts
            for p in iter_concepts(Path(result["bundle"])):
                self.assertNotIn(".sac", p.parts)

    def test_orchestrate_plan_only(self):
        with tempfile.TemporaryDirectory() as td:
            host = Path(td)
            result = orchestrate(
                host,
                [FIXTURE],
                system_name="Fixture System",
                bundle_name="knowledge",
                author=AUTHOR,
                plan_only=True,
            )
            self.assertEqual(result["phases"], ["init-bundle", "plan"])
            self.assertIsNone(result["materialize"])
            self.assertEqual(result["graph"]["node_count"], 0)
            areas = {a["id"] for a in result["plan"]["focus_areas"]}
            for needed in ("packages", "containers", "iac", "k8s", "cicd", "identity"):
                self.assertIn(needed, areas)
            md = Path(result["bundle"]) / ".sac" / "re-plan.md"
            text = md.read_text(encoding="utf-8")
            self.assertIn("- [ ]", text)
            self.assertIn("codebase-walker", text)
            self.assertIn("iac-reverse-engineer", text)
            self.assertIn("java-codebase-walker", text)
            self.assertIn("terraform-reverse-engineer", text)
            spec_ids = {s["id"] for s in result["plan"].get("specialists") or []}
            self.assertIn("lang-java", spec_ids)
            self.assertIn("iac-terraform", spec_ids)
            self.assertNotIn("lang-python", spec_ids)
            self.assertNotIn("iac-cdk", spec_ids)

    def test_orchestrate_from_plan_area_scoped(self):
        with tempfile.TemporaryDirectory() as td:
            host = Path(td)
            planned = orchestrate(
                host,
                [FIXTURE],
                system_name="Fixture System",
                bundle_name="knowledge",
                author=AUTHOR,
                plan_only=True,
            )
            plan_json = Path(planned["bundle"]) / ".sac" / "re-plan.json"
            result = orchestrate(
                host,
                [FIXTURE],
                system_name="Fixture System",
                bundle_name="knowledge",
                author=AUTHOR,
                from_plan=plan_json,
                area="packages",
            )
            self.assertIn("capture", result["phases"])
            domains = (result["materialize"] or {}).get("domains") or []
            self.assertEqual(domains, ["packages"])
            pkgs = list((Path(result["bundle"]) / "packages").glob("*.md"))
            pkgs = [p for p in pkgs if p.name != "index.md"]
            self.assertGreater(len(pkgs), 0)

    def test_orchestrate_from_plan_specialist_is_enrichment_only(self):
        with tempfile.TemporaryDirectory() as td:
            host = Path(td)
            planned = orchestrate(
                host,
                [FIXTURE],
                system_name="Fixture System",
                bundle_name="knowledge",
                author=AUTHOR,
                plan_only=True,
            )
            plan_json = Path(planned["bundle"]) / ".sac" / "re-plan.json"
            result = orchestrate(
                host,
                [FIXTURE],
                system_name="Fixture System",
                bundle_name="knowledge",
                author=AUTHOR,
                from_plan=plan_json,
                area="lang-java",
            )
            self.assertIn("enrichment", result["phases"])
            self.assertNotIn("capture", result["phases"])
            self.assertEqual((result["materialize"] or {}).get("domains"), [])


class TestPlan(unittest.TestCase):
    def test_plan_fixture_detects_domains_and_checklists(self):
        plan = build_plan([FIXTURE], system_name="Fixture System")
        self.assertEqual(plan["version"], "1")
        self.assertEqual(plan["roots"][0]["layout"], "monorepo")
        self.assertTrue({"npm", "maven"} <= set(plan["ecosystems"]))
        area_ids = {a["id"] for a in plan["focus_areas"]}
        for needed in ("packages", "containers", "iac", "k8s", "cicd", "identity", "network-iam"):
            self.assertIn(needed, area_ids, area_ids)
        ranked = [a["id"] for a in sorted(plan["focus_areas"], key=lambda x: x["rank"])]
        self.assertEqual(ranked, [a["id"] for a in plan["focus_areas"]])
        agents = {a["id"]: a["agent"] for a in plan["focus_areas"]}
        self.assertEqual(agents["packages"], "codebase-walker")
        self.assertEqual(agents["iac"], "iac-reverse-engineer")
        self.assertEqual(agents["k8s"], "iac-reverse-engineer")
        self.assertEqual(agents["network-iam"], "network-iam-topology")
        self.assertEqual(agents["cicd"], "cicd-reverse-engineer")
        self.assertEqual(agents["identity"], "identity-auth-discoverer")
        spec_ids = {s["id"] for s in plan.get("specialists") or []}
        self.assertIn("lang-java", spec_ids)
        self.assertIn("lang-typescript", spec_ids)
        self.assertIn("iac-terraform", spec_ids)
        self.assertIn("iac-helm", spec_ids)
        for absent in ("lang-python", "lang-rust", "lang-other", "iac-cdk", "iac-pulumi", "iac-kustomize", "iac-cloudformation"):
            self.assertNotIn(absent, spec_ids)
        self.assertEqual(agents["lang-java"], "java-codebase-walker")
        self.assertEqual(next(a for a in plan["focus_areas"] if a["id"] == "lang-java")["title"], "Java (Gradle / Maven)")
        self.assertEqual(agents["lang-typescript"], "typescript-codebase-walker")
        self.assertEqual(agents["iac-terraform"], "terraform-reverse-engineer")
        self.assertEqual(agents["iac-helm"], "helm-reverse-engineer")
        java = next(a for a in plan["focus_areas"] if a["id"] == "lang-java")
        java_items = {i["id"] for i in java["checklist"]}
        self.assertIn("inventory-maven", java_items)
        self.assertNotIn("inventory-gradle", java_items)
        self.assertEqual(java.get("kind"), "language")
        self.assertEqual(java.get("parent"), "packages")
        self.assertEqual(java.get("scan_domains"), [])
        for area in plan["focus_areas"]:
            self.assertGreaterEqual(area["signal"], 1)
            self.assertTrue(area["checklist"])
            for item in area["checklist"]:
                self.assertEqual(item["status"], "pending")
                self.assertIn("id", item)
                self.assertIn("text", item)

    def test_plan_java_gradle_and_mixed_are_first_class(self):
        with tempfile.TemporaryDirectory() as td:
            gradle_only = Path(td) / "gradle-app"
            gradle_only.mkdir()
            (gradle_only / "settings.gradle.kts").write_text("rootProject.name = \"demo\"\n", encoding="utf-8")
            (gradle_only / "build.gradle.kts").write_text("plugins { java }\n", encoding="utf-8")
            gplan = build_plan([gradle_only], system_name="Gradle Only")
            g_ids = {a["id"] for a in gplan["focus_areas"]}
            self.assertIn("lang-java", g_ids)
            self.assertNotIn("lang-typescript", g_ids)
            g_java = next(a for a in gplan["focus_areas"] if a["id"] == "lang-java")
            self.assertEqual(g_java["title"], "Java (Gradle / Maven)")
            self.assertIn("inventory-gradle", {i["id"] for i in g_java["checklist"]})
            self.assertNotIn("inventory-maven", {i["id"] for i in g_java["checklist"]})

            mixed = Path(td) / "mixed-java"
            mixed.mkdir()
            (mixed / "pom.xml").write_text(
                "<project><artifactId>mixed</artifactId></project>\n", encoding="utf-8"
            )
            (mixed / "settings.gradle").write_text("rootProject.name = 'mixed'\n", encoding="utf-8")
            (mixed / "build.gradle").write_text("apply plugin: 'java'\n", encoding="utf-8")
            mplan = build_plan([mixed], system_name="Mixed Java")
            m_java = next(a for a in mplan["focus_areas"] if a["id"] == "lang-java")
            self.assertEqual(m_java["title"], "Java (Gradle / Maven)")
            m_items = {i["id"] for i in m_java["checklist"]}
            self.assertIn("inventory-gradle", m_items)
            self.assertIn("inventory-maven", m_items)
            self.assertIn("mixed", m_items)
            # Both build systems are first-class peers in a mixed repo
            self.assertLess(
                [i["id"] for i in m_java["checklist"]].index("inventory-gradle"),
                [i["id"] for i in m_java["checklist"]].index("inventory-maven"),
            )

    def test_plan_does_not_spawn_absent_specialists(self):
        with tempfile.TemporaryDirectory() as td:
            py = Path(td) / "py-only"
            py.mkdir()
            (py / "pyproject.toml").write_text("[project]\nname = \"x\"\n", encoding="utf-8")
            plan = build_plan([py], system_name="Py Only")
            ids = {a["id"] for a in plan["focus_areas"]}
            self.assertIn("lang-python", ids)
            self.assertEqual(next(a for a in plan["focus_areas"] if a["id"] == "lang-python")["agent"], "python-codebase-walker")
            self.assertNotIn("lang-java", ids)
            self.assertNotIn("lang-typescript", ids)
            self.assertNotIn("iac-terraform", ids)

            go = Path(td) / "go-only"
            go.mkdir()
            (go / "go.mod").write_text("module example.com/x\n", encoding="utf-8")
            gplan = build_plan([go], system_name="Go Only")
            g_ids = {a["id"] for a in gplan["focus_areas"]}
            self.assertIn("lang-other", g_ids)
            self.assertNotIn("lang-java", g_ids)
            self.assertEqual(next(a for a in gplan["focus_areas"] if a["id"] == "lang-other")["agent"], "other-codebase-walker")

    def test_plan_writes_and_mark_progress(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "knowledge"
            bundle.mkdir()
            written = write_plan(bundle, [FIXTURE], system_name="Fixture System")
            md = bundle / ".sac" / "re-plan.md"
            js = bundle / ".sac" / "re-plan.json"
            self.assertTrue(md.is_file())
            self.assertTrue(js.is_file())
            text = md.read_text(encoding="utf-8")
            self.assertIn("# Reverse-engineering plan: Fixture System", text)
            self.assertIn("- [ ] `inventory`", text)
            self.assertNotIn("- [x]", text)
            self.assertIn("codebase-walker", text)
            marked_java = mark_checklist(bundle, area="lang-java", item="inventory-maven", status="done")
            self.assertGreaterEqual(marked_java["checklist"]["done"], 1)
            marked = mark_checklist(bundle, area="packages", item="inventory", status="done")
            self.assertGreaterEqual(marked["checklist"]["done"], 2)
            reloaded = load_plan(bundle)
            pkg = next(a for a in reloaded["focus_areas"] if a["id"] == "packages")
            inv = next(i for i in pkg["checklist"] if i["id"] == "inventory")
            self.assertEqual(inv["status"], "done")
            text2 = md.read_text(encoding="utf-8")
            self.assertIn("- [x] `inventory`", text2)
            blocked = mark_checklist(
                bundle, area="packages", item="enrich", status="blocked", note="no owner in repo"
            )
            self.assertEqual(blocked["checklist"]["blocked"], 1)
            text3 = md.read_text(encoding="utf-8")
            self.assertIn("blocked", text3)
            for p in iter_concepts(bundle):
                self.assertNotIn(".sac", p.parts)


class TestIngest(unittest.TestCase):
    def test_wiki_and_tickets(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "k"
            ensure_bundle(bundle)
            w = ingest_dir(bundle, ROOT / "tests" / "fixtures" / "wiki", author=AUTHOR)
            self.assertGreater(w["created"] + w["updated"], 0)
            t = ingest_tickets(
                bundle,
                json.loads((ROOT / "tests" / "fixtures" / "tickets.json").read_text()),
                author=AUTHOR,
            )
            self.assertGreater(t["created"] + t["updated"], 0)

    def test_wiki_ingest_refreshes_catalog_with_preexisting_integer_title(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "knowledge"
            source = root / "wiki"
            ensure_bundle(bundle)
            source.mkdir()
            (bundle / "discoveries" / "legacy-numeric-title.md").write_text(
                "---\ntype: Discovery\ntitle: 421\n"
                "description: Pre-existing numeric title\n---\n\n# 421\n",
                encoding="utf-8",
            )
            (source / "new-page.md").write_text("# New page\n", encoding="utf-8")

            stats = ingest_dir(bundle, source, author=AUTHOR)

            self.assertEqual(stats["created"], 1)
            index = (bundle / "discoveries" / "index.md").read_text(encoding="utf-8")
            self.assertIn(
                "- [421](/discoveries/legacy-numeric-title.md)",
                index,
            )
            self.assertIn("- [New page](/discoveries/wiki-new-page.md)", index)


class TestTicketNormalization(unittest.TestCase):
    """Raw Jira REST nests everything but `key` under `fields{}`."""

    def test_jira_rest_shape(self):
        from sac_ingest_tickets import normalize_ticket
        got = normalize_ticket({
            "key": "ABC-1",
            "fields": {
                "summary": "Configure the widget",
                "status": {"name": "Done"},
                "labels": ["x"],
                "issuetype": {"name": "Epic"},
                "description": {"type": "doc", "content": [
                    {"type": "paragraph", "content": [
                        {"type": "text", "text": "Body here"}]}]},
            },
        })
        self.assertEqual(got["title"], "Configure the widget")
        self.assertEqual(got["status"], "Done")
        self.assertEqual(got["labels"], ["x"])
        self.assertEqual(got["type"], "epic")
        self.assertIn("Body here", got["body"])

    def test_flat_status_is_not_discarded(self):
        """Independent precedence bug: a flat `"status": "Done"` became
        "unknown" whenever `state` was absent, because the conditional read
        `state` in the else branch."""
        from sac_ingest_tickets import normalize_ticket
        self.assertEqual(normalize_ticket({"key": "A-1", "status": "Done"})["status"], "Done")

    def test_github_shape_still_works(self):
        from sac_ingest_tickets import normalize_ticket
        got = normalize_ticket({"number": 7, "title": "T", "state": "open", "body": "b"})
        self.assertEqual(got["status"], "open")
        self.assertEqual(got["title"], "T")


class TestWikiClassify(unittest.TestCase):
    def test_runbook_gets_the_runbook_type(self):
        """Wiki runbooks still classify as `Runbook` (a PKC noun). SAC does not
        register Runbook; mixed bundles merge PKC schemas at validate time."""
        from sac_ingest_wiki import classify
        self.assertEqual(classify("oncall-runbook.md", ""), "Runbook")

    def test_default_type_is_caller_controlled(self):
        from sac_ingest_wiki import classify
        self.assertEqual(classify("requirements.md", ""), "Discovery")
        self.assertEqual(classify("requirements.md", "", default="Requirement"), "Requirement")


class TestCurateHook(unittest.TestCase):
    def test_hook_script_is_not_a_no_op(self):
        """It previously consisted of `exit 0`, so the registered PostToolUse
        hook fired and did nothing. Guard against silently reverting to that."""
        script = (ROOT / "scripts" / "sac-curate.sh").read_text(encoding="utf-8")
        self.assertIn("refresh_catalog_index", script)

    def test_hook_refreshes_the_edited_files_catalog(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "knowledge"
            (bundle / "services").mkdir(parents=True)
            (bundle / "index.md").write_text(
                "---\ntype: Bundle\ntitle: T\n---\n\n# T\n", encoding="utf-8")
            edited = bundle / "services" / "x.md"
            edited.write_text(
                "---\ntype: Service\ntitle: Alpha Service\n---\n\n# Alpha\n", encoding="utf-8")
            env = {
                **__import__("os").environ,
                "CLAUDE_PLUGIN_ROOT": str(ROOT),
                "CLAUDE_TOOL_FILE_PATH": str(edited),
            }
            subprocess.run(["bash", str(ROOT / "scripts" / "sac-curate.sh")],
                           env=env, capture_output=True, timeout=60)
            index = bundle / "services" / "index.md"
            self.assertTrue(index.is_file(), "hook did not create the catalog index")
            self.assertIn("Alpha Service", index.read_text(encoding="utf-8"))


class TestAppendLog(unittest.TestCase):
    def test_entries_are_not_lost(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td)
            ensure_bundle(bundle)
            for i in range(6):
                append_log(bundle, f"entry {i}")
            body = (bundle / "log.md").read_text(encoding="utf-8")
        for i in range(6):
            self.assertIn(f"entry {i}", body)

    def test_no_sidecar_lock_file_is_left_in_the_bundle(self):
        """The lock targets the log itself; a `.lock` sidecar would show up in
        git status and in any directory walk over the bundle."""
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td)
            ensure_bundle(bundle)
            append_log(bundle, "one")
            self.assertEqual(list(bundle.glob("*.lock")), [])


class TestWriteConceptModes(unittest.TestCase):
    def _bundle(self, td):
        b = Path(td)
        ensure_bundle(b)
        return b

    def test_create_only_does_not_touch_an_existing_body(self):
        """`merge` protects frontmatter, never the body — a non-empty body
        always wins. Right for re-capture, catastrophic for a scaffolding pass
        re-run after enrichment, which flattens every concept back to a stub and
        reports "updated" for each one."""
        with tempfile.TemporaryDirectory() as td:
            b = self._bundle(td)
            fm = {"type": "Service", "title": "X"}
            write_concept(b, "services/x.md", fm, "# X\n\nEnriched body\n")
            _, action = write_concept(b, "services/x.md", fm, "# X\n\nStub\n",
                                      create_only=True)
            self.assertEqual(action, "exists")
            self.assertIn("Enriched body", (b / "services" / "x.md").read_text(encoding="utf-8"))

    def test_default_still_replaces_the_body(self):
        """Unchanged behaviour: this is what re-capture depends on."""
        with tempfile.TemporaryDirectory() as td:
            b = self._bundle(td)
            fm = {"type": "Service", "title": "X"}
            write_concept(b, "services/x.md", fm, "# X\n\nOld\n")
            _, action = write_concept(b, "services/x.md", fm, "# X\n\nNew\n")
            self.assertEqual(action, "updated")
            self.assertIn("New", (b / "services" / "x.md").read_text(encoding="utf-8"))

    def test_truth_state_refusal_is_distinguishable_from_a_no_op(self):
        """Both used to return "skipped", so a caller could not tell "already
        correct" from "refused to write, your change was discarded"."""
        with tempfile.TemporaryDirectory() as td:
            b = self._bundle(td)
            write_concept(b, "services/x.md",
                          {"type": "Service", "title": "X", "truth_state": "superseded"},
                          "# X\n\nBody\n")
            _, refused = write_concept(b, "services/x.md",
                                       {"type": "Service", "title": "X"}, "# X\n\nNew\n")
            self.assertEqual(refused, "refused")

            b2 = Path(td) / "b2"
            ensure_bundle(b2)
            fm = {"type": "Service", "title": "Y", "stable_timestamp": True}
            write_concept(b2, "services/y.md", fm, "# Y\n\nSame\n")
            _, noop = write_concept(b2, "services/y.md", {**fm}, "# Y\n\nSame\n")
            self.assertEqual(noop, "skipped")


class TestC4(unittest.TestCase):
    def test_inventory_and_generate(self):
        from sac_c4 import inventory, generate_views, classify_c4
        self.assertEqual(classify_c4("Service"), "Container")
        self.assertEqual(classify_c4("ContainerImage"), None)  # Docker ≠ C4 container
        self.assertEqual(classify_c4("SoftwareContainer"), "Container")
        self.assertEqual(classify_c4("Person"), "Person")
        inv = inventory(SAMPLE)
        self.assertGreaterEqual(len(inv["SoftwareSystem"]), 1)
        views = generate_views(SAMPLE, system="Northstar Commerce", write=False)
        self.assertIn("flowchart", views["context"]["mermaid"])
        self.assertIn("workspace", views["structurizr_dsl"])

    def test_structurizr_scan(self):
        from sac_scan_structurizr import scan_structurizr
        # scan sample dsl if present
        data = scan_structurizr(SAMPLE)
        self.assertIn("containers", data)


class TestDiagramsAndCode(unittest.TestCase):
    def test_scan_diagrams_from_sample(self):
        from sac_scan_diagrams import scan_diagrams
        # sample-knowledge has mermaid fences
        found = scan_diagrams(ROOT / "sample-knowledge")
        self.assertGreaterEqual(len(found), 5)
        formats = {d["format"] for d in found}
        self.assertTrue("mermaid" in formats or "plantuml" in formats)
        kinds = {d["kind"] for d in found}
        self.assertTrue(any(k.endswith("Diagram") or k == "Wireframe" for k in kinds))

    def test_scan_code_structure_on_scripts(self):
        from sac_scan_code_structure import scan_code_structure
        data = scan_code_structure(ROOT / "scripts")
        self.assertGreater(len(data["modules"]), 0)
        self.assertGreater(len(data["functions"]), 0)

    def test_types_include_code_and_diagrams(self):
        from sac_validate import load_schema_registry
        types = {t["type"] for t in load_schema_registry()["types"]}
        for name in ("Module", "Class", "Method", "Function", "Wireframe",
                     "ArchitectureDiagram", "ClassDiagram", "ErdDiagram",
                     "SequenceDiagram", "StateMachineDiagram"):
            self.assertIn(name, types)


class TestSchemaPack(unittest.TestCase):
    def test_registry_loads(self):
        from sac_validate import load_schema_registry
        reg = load_schema_registry()
        types = {x["type"] for x in reg["types"]}
        self.assertIn("Service", types)
        self.assertIn("Database", types)
        self.assertIn("Cache", types)
        self.assertIn("Event", types)
        self.assertIn("WebApp", types)
        self.assertIn("ApiContract", types)
        self.assertNotIn("DecisionRecord", types)
        self.assertNotIn("TicketLink", types)
        self.assertNotIn("AgentNode", types)
        self.assertIn("calls", reg["relations"]["all"])

    def test_sample_schema_validate(self):
        v = validate_bundle(SAMPLE, schema=True)
        self.assertEqual(v["errors"], 0)
        self.assertGreaterEqual(v["node_count"], 20)


class TestFrontmatterRoundTrip(unittest.TestCase):
    """parse(dump(x)) == x.

    Regression: `_fmt_scalar` escaped backslashes and quotes on write, `_scalar`
    stripped only the surrounding quotes on read. Every write-modify-write cycle
    re-escaped already-escaped text, doubling the backslash count each pass, so
    any maintenance script that edited one field corrupted every quoted string
    in the file. It was self-concealing too: reading back with the same parser
    returned a value that looked correct.
    """

    VALUES = [
        '[{"a":"b"}]',          # JSON payload — the case that surfaced this
        "back\\slash",
        'quote"inside',
        'both\\"mixed',
        ":colon",               # forces quoting via the punctuation test
        "plain",
    ]

    def test_single_round_trip_is_identity(self):
        for v in self.VALUES:
            with self.subTest(value=v):
                fm = {"type": "Concept", "title": "T", "v": v}
                self.assertEqual(parse_frontmatter(dump_frontmatter(fm))[0]["v"], v)

    def test_repeated_round_trips_do_not_grow(self):
        fm = {"type": "Concept", "title": "T", "sources_json": '[{"a":"b"}]'}
        first = None
        for _ in range(5):
            text = dump_frontmatter(fm)
            line = [l for l in text.splitlines() if l.startswith("sources_json")][0]
            if first is None:
                first = line
            self.assertEqual(line, first, "escaping grew across a round trip")
            fm, _ = parse_frontmatter(text)


class TestCatalogIndex(unittest.TestCase):
    def _bundle(self, td, title):
        bundle = Path(td)
        ensure_bundle(bundle)
        (bundle / "services").mkdir(exist_ok=True)
        (bundle / "services" / "x.md").write_text(
            f"---\ntype: Service\ntitle: {title}\n---\n\n# X\n", encoding="utf-8")
        refresh_catalog_index(bundle, "services")
        return (bundle / "services" / "index.md").read_text(encoding="utf-8")

    def test_bracketed_title_still_yields_a_parseable_link(self):
        """A title like `[AREA] Thing` must not render as `[[AREA] Thing](...)`.

        okf-graph's link regex cannot match a nested-bracket label, and the
        result is a MISSING edge, not a broken one — validate only reports
        broken edges, so the concept silently loses its catalog backlink."""
        import re
        with tempfile.TemporaryDirectory() as td:
            body = self._bundle(td, "[AREA] Thing")
        line = [l for l in body.splitlines() if l.startswith("- [")][0]

        # 1. The brackets are backslash-escaped, which is what CommonMark asks
        #    for and what stops the label from opening a nested pair.
        self.assertIn(r"\[AREA\]", line, f"label not escaped: {line!r}")

        # 2. A bracket-aware reader recovers the target.
        aware = re.compile(r"\[((?:\\.|\[[^\[\]]*\]|[^\]])+)\]\(([^)]+)\)")
        found = aware.findall(line)
        self.assertTrue(found, f"unparseable catalog entry: {line!r}")
        self.assertEqual(found[0][1], "/services/x.md")

        # 3. Worth stating explicitly: escaping alone does NOT rescue a reader
        #    whose label class is `[^\]]+`, because that class has no notion of
        #    an escape and still stops at the literal `]`. This fix therefore
        #    depends on the matching reader change landing too — neither half
        #    is sufficient alone.
        strict = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
        self.assertFalse(strict.findall(line))

    def test_yaml_scalar_titles_render_as_text(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td)
            ensure_bundle(bundle)
            services = bundle / "services"
            cases = {
                "integer": ("421", "421"),
                "boolean": ("false", "False"),
                "date-like": ("2026-08-31", "2026-08-31"),
            }
            for slug, (yaml_title, _expected) in cases.items():
                (services / f"{slug}.md").write_text(
                    f"---\ntype: Service\ntitle: {yaml_title}\n---\n\n# {yaml_title}\n",
                    encoding="utf-8",
                )

            refresh_catalog_index(bundle, "services")

            index = (services / "index.md").read_text(encoding="utf-8")
            for slug, (_yaml_title, expected) in cases.items():
                with self.subTest(title=slug):
                    self.assertIn(f"- [{expected}](/services/{slug}.md)", index)

    def test_refuses_a_catalog_this_plugin_does_not_declare(self):
        """Bundles are shared with sibling plugins that own other catalogs and
        render them differently. Rewriting one of theirs into our format is not
        ours to do."""
        self.assertNotIn("lakehouses", CATALOGS)
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td)
            ensure_bundle(bundle)
            foreign = bundle / "lakehouses"
            foreign.mkdir()
            marker = "- [Untouched](/lakehouses/a.md) · annotated\n"
            (foreign / "index.md").write_text(marker, encoding="utf-8")
            refresh_catalog_index(bundle, "lakehouses")
            self.assertEqual((foreign / "index.md").read_text(encoding="utf-8"), marker)


class TestResolveKnowledgeRoot(unittest.TestCase):
    def test_configured_root_wins_when_initialized(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            for name in ("knowledge", "sample-knowledge"):
                (repo / name).mkdir()
                (repo / name / "index.md").write_text("# x\n", encoding="utf-8")
            self.assertEqual(resolve_knowledge_root(repo).name, "knowledge")

    def test_falls_back_to_sample_only_when_intended_root_is_not_a_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / "knowledge").mkdir()          # exists but has no index.md
            (repo / "sample-knowledge").mkdir()
            (repo / "sample-knowledge" / "index.md").write_text("# x\n", encoding="utf-8")
            self.assertEqual(resolve_knowledge_root(repo).name, "sample-knowledge")


class TestWriteConcept(unittest.TestCase):
    def test_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td)
            ensure_bundle(bundle)
            fm = {"type": "Service", "title": "X", "truth_state": "current", "stable_timestamp": True}
            _, a = write_concept(bundle, "services/x.md", fm, "# X\n\nBody\n")
            _, b = write_concept(bundle, "services/x.md", {**fm}, "# X\n\nBody\n")
            self.assertEqual(a, "created")
            self.assertEqual(b, "skipped")


class TestRequiredIdentity(unittest.TestCase):
    def test_resolve_author_fail_closed(self):
        import os
        from sac_common import resolve_author

        prev = os.environ.pop("SECOND_BRAIN_IDENTITY", None)
        try:
            with self.assertRaises(SystemExit):
                resolve_author(None)
            with self.assertRaises(SystemExit):
                resolve_author("")
            self.assertEqual(
                resolve_author("grok-bot/northstar-console"),
                "grok-bot/northstar-console",
            )
        finally:
            if prev is not None:
                os.environ["SECOND_BRAIN_IDENTITY"] = prev

    def test_flag_beats_env(self):
        import os
        from sac_common import resolve_author

        prev = os.environ.get("SECOND_BRAIN_IDENTITY")
        os.environ["SECOND_BRAIN_IDENTITY"] = "grok-bot/northstar-console"
        try:
            self.assertEqual(resolve_author(None), "grok-bot/northstar-console")
            self.assertEqual(resolve_author(AUTHOR), AUTHOR)
        finally:
            if prev is None:
                os.environ.pop("SECOND_BRAIN_IDENTITY", None)
            else:
                os.environ["SECOND_BRAIN_IDENTITY"] = prev

    def test_capture_stamps_author_and_emits_event(self):
        from sac_common import parse_frontmatter, path_for_type

        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "knowledge"
            ensure_bundle(bundle, "Test System")
            scan = full_scan(FIXTURE)
            capture_scan(bundle, scan, system_name="Test System", author=AUTHOR)
            rel = path_for_type("System", "test-system")
            fm, _ = parse_frontmatter((bundle / rel.lstrip("/")).read_text(encoding="utf-8"))
            self.assertEqual(fm.get("author"), AUTHOR)
            events = [
                p
                for p in (bundle / "write-events").glob("*.md")
                if p.name != "index.md"
            ]
            self.assertGreater(len(events), 0, "expected WriteEvent nodes")
            ev_fm, _ = parse_frontmatter(events[0].read_text(encoding="utf-8"))
            self.assertEqual(ev_fm.get("type"), "WriteEvent")
            self.assertEqual(ev_fm.get("author"), AUTHOR)

    def test_cli_capture_without_identity_fails(self):
        import os
        import subprocess

        env = os.environ.copy()
        env.pop("SECOND_BRAIN_IDENTITY", None)
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "sac_capture.py"),
                    "--repo",
                    td,
                    "--root",
                    str(FIXTURE),
                    "--system",
                    "X",
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("identity", (r.stdout + r.stderr).lower())


class TestPackReverseIndex(unittest.TestCase):
    """Inbound edges: rg prefilter must match a full scan (same node set)."""

    FAKE_RG = ROOT / "tests/fixtures/fake_rg.py"

    def setUp(self):
        self._saved = os.environ.get("SAC_RG_PATH")
        self.FAKE_RG.chmod(0o755)
        os.environ["SAC_RG_PATH"] = str(self.FAKE_RG)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("SAC_RG_PATH", None)
        else:
            os.environ["SAC_RG_PATH"] = self._saved

    def test_inbound_only_neighbor_is_in_pack(self):
        """A concept that points *at* the seed used to be invisible unless the
        seed pointed back. load_graph undirected that; rg inbound must too."""
        tmp = Path(tempfile.mkdtemp())
        try:
            services = tmp / "services"
            services.mkdir()
            (tmp / "index.md").write_text(
                '---\nokf_version: "0.2"\ntitle: t\n---\n', encoding="utf-8"
            )
            (services / "root.md").write_text(
                "---\ntype: Service\ntitle: Root\n---\n# Root\n",
                encoding="utf-8",
            )
            (services / "caller.md").write_text(
                "---\n"
                "type: Service\n"
                "title: Caller\n"
                "links:\n"
                "  - target: /services/root.md\n"
                "    rel: calls\n"
                "---\n# Caller\n",
                encoding="utf-8",
            )
            scan = pack(tmp, "services/root.md", hops=1, max_nodes=8, use_rg=False)
            accel = pack(tmp, "services/root.md", hops=1, max_nodes=8, use_rg=True)
            scan_paths = {c["path"] for c in scan["concepts"]}
            accel_paths = {c["path"] for c in accel["concepts"]}
            self.assertIn("/services/caller.md", scan_paths)
            self.assertEqual(scan_paths, accel_paths)
            self.assertEqual(accel["reverse_index"], "rg")
            self.assertEqual(scan["reverse_index"], "scan")
        finally:
            shutil.rmtree(tmp)

    def test_find_rg_fails_closed_on_unusable_override(self):
        from sac_common import find_rg

        os.environ["SAC_RG_PATH"] = "/definitely/not/a/real/rg-binary"
        self.assertIsNone(find_rg())

    def test_search_rg_matches_scan_on_sample(self):
        scan = search(SAMPLE, "service", use_rg=False)
        accel = search(SAMPLE, "service", use_rg=True)
        self.assertGreaterEqual(scan["count"], 1)
        self.assertEqual((scan["engine"], accel["engine"]), ("scan", "rg"))
        self.assertEqual(
            [r["path"] for r in scan["results"]], [r["path"] for r in accel["results"]]
        )
        self.assertEqual(
            [r["score"] for r in scan["results"]], [r["score"] for r in accel["results"]]
        )

    def test_search_rg_path_does_not_walk_the_bundle(self):
        """The prefilter exists to avoid touching non-matching files; the rg
        path must not materialize iter_concepts() (it did, plus a resolve()
        per file -- the PKC v0.9.0 storm)."""
        import sac_search

        real = sac_search.iter_concepts

        def boom(_bundle):
            raise AssertionError("rg path must not materialize iter_concepts()")

        sac_search.iter_concepts = boom
        try:
            out = search(SAMPLE, "service", use_rg=True)
        finally:
            sac_search.iter_concepts = real
        self.assertEqual(out["engine"], "rg")
        self.assertGreaterEqual(out["count"], 1)

    def test_pack_rg_matches_scan_on_sample(self):
        scan = pack(SAMPLE, "services/order-service.md", hops=2, max_nodes=200, use_rg=False)
        accel = pack(SAMPLE, "services/order-service.md", hops=2, max_nodes=200, use_rg=True)
        self.assertGreaterEqual(scan["node_count"], 3)
        self.assertEqual(scan["node_count"], accel["node_count"])
        self.assertEqual(
            sorted(c["path"] for c in scan["concepts"]),
            sorted(c["path"] for c in accel["concepts"]),
        )
        self.assertEqual(accel["reverse_index"], "rg")
        self.assertEqual(scan["reverse_index"], "scan")
        self.assertIn("flowchart", accel["mermaid"])


class TestNestedRelMap(unittest.TestCase):
    def test_iter_link_edges_reads_rel_map(self):
        from sac_graph import iter_link_edges

        fm, _ = parse_frontmatter(
            "---\ntitle: M\nrel:\n  decides:\n    - /decisions/a.md\n  follows_up: /meetings/m0.md\n"
            "links:\n  - target: /features/f.md\n    rel: discusses\n---\n"
        )
        self.assertEqual(
            set(iter_link_edges("/meetings/m.md", fm)),
            {
                ("/meetings/m.md", "/features/f.md", "discusses"),
                ("/meetings/m.md", "/decisions/a.md", "decides"),
                ("/meetings/m.md", "/meetings/m0.md", "follows_up"),
            },
        )


class TestCodeRetrievalCore(unittest.TestCase):
    """Retrieval-lab core: Python module pages with code, constants and Used-by;
    BM25 + identifier search with best-section reads; code-safe scrubbing."""

    def _repo(self) -> Path:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        pkg = tmp / "src" / "shop"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("")
        (pkg / "pricing.py").write_text(
            '"""Price rules for the shop."""\n\nMAX_DISCOUNT_PCT = 40\nAPI_TOKEN = "abcd1234efgh5678"\n\n'
            "def apply_discount(price, pct):\n    return price * (1 - min(pct, MAX_DISCOUNT_PCT) / 100)\n"
        )
        (pkg / "checkout.py").write_text(
            '"""Checkout flow."""\nfrom shop.pricing import apply_discount\n\n'
            "def total(cart):\n    return sum(apply_discount(i.price, i.pct) for i in cart)\n\n"
            "def pay(cart):\n    return total(cart)\n"
        )
        (pkg / "api.py").write_text(
            "from shop.checkout import total\n\ndef handler(cart):\n    return total(cart)\n"
        )
        tests = tmp / "tests"
        tests.mkdir()
        (tests / "test_pricing.py").write_text("def test_apply_discount():\n    assert True\n")
        return tmp

    def test_scanner_adds_code_constants_and_two_level_used_by(self):
        from sac_scan_code_structure import scan_code_structure

        data = scan_code_structure(self._repo())
        mods = {m["name"]: m for m in data["modules"]}
        py = mods["src.shop.pricing"]["python"][0]
        self.assertEqual(py["summary"], "Price rules for the shop.")
        self.assertIn("MAX_DISCOUNT_PCT = 40", py["constants"])
        used = "\n".join(py["used_by"])
        self.assertIn("`apply_discount` used by: shop.checkout: total", used)
        self.assertIn("then reached from: shop.api: handler", used)
        self.assertNotIn("python", mods["tests.test_pricing"])  # tests carry no code body
        self.assertTrue(mods["tests.test_pricing"]["test"])

    def test_capture_writes_module_page_and_search_finds_section(self):
        repo = self._repo()
        bundle = repo / "knowledge"
        from sac_scan import full_scan

        capture_scan(bundle, full_scan(repo), system_name="Shop", author="test/sac")
        page = (bundle / "modules" / "src-shop-pricing.md").read_text(encoding="utf-8")
        self.assertIn("## Code", page)
        self.assertIn("## Used by (other modules)", page)
        self.assertIn("API_TOKEN = \"[REDACTED_SECRET]\"", page)
        self.assertNotIn("abcd1234efgh5678", page)
        test_page = (bundle / "modules" / "tests-test_pricing.md").read_text(encoding="utf-8")
        self.assertIn("test_code: true", test_page)

        for use_rg in (False, True):
            out = search(bundle, "what is the maximum discount percent", use_rg=use_rg, sections=2)
            self.assertEqual(out["results"][0]["path"], "modules/src-shop-pricing.md", out["results"][:3])
            self.assertIn("MAX_DISCOUNT_PCT", "\n".join(s["text"] for s in out["sections"]))
        # identifier field: the exact function name finds its module, not the test stub
        out = search(bundle, "apply_discount", use_rg=False)
        self.assertEqual(out["results"][0]["path"], "modules/src-shop-pricing.md")
        self.assertFalse(any("test" in r["path"] for r in out["results"]))
        # unless the query asks about tests
        out = search(bundle, "tests for apply_discount", use_rg=False)
        self.assertTrue(any("tests-test_pricing" in r["path"] for r in out["results"]))

    def test_scrub_code_keeps_ordinary_code(self):
        from sac_common import scrub_code

        src = (
            'token = os.environ.get("GITHUB_TOKEN")\nTOKEN_ENV = "GITHUB_TOKEN"\n'
            'skill_info = resolve(skill_id)\nurl = "git@github.com:o/r.git"\n'
            'password: str = "hunter2hunter2"\nkey = "sk-abcdefghijklmnop"\n'
        )
        out, labels = scrub_code(src)
        for keep in ('os.environ.get("GITHUB_TOKEN")', 'TOKEN_ENV = "GITHUB_TOKEN"',
                     "skill_info = resolve(skill_id)", "git@github.com:o/r.git"):
            self.assertIn(keep, out)
        self.assertNotIn("hunter2hunter2", out)
        self.assertNotIn("sk-abcdefghijklmnop", out)
        self.assertTrue(labels)



class TestSearchWholeWordCorpusStats(unittest.TestCase):
    """SAC#57: whole words only, stop words dropped, trust frontmatter never
    scored, collection statistics from the whole bundle."""

    def _bundle(self, tmp: Path, trust: str) -> Path:
        b = tmp / "knowledge"
        pages = {
            "components/alpha.md": ("Alpha", "Handles the retry budget when a call fails."),
            "components/beta.md": ("Beta", "Writes the catalog and the dialog strings."),
            "components/gamma.md": ("Gamma", "Different, specific modules modify state."),
            "components/delta.md": ("Delta", "Retry budget, retry budget, retry budget."),
        }
        for rel, (title, body) in pages.items():
            f = b / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(
                f"---\ntype: Component\ntitle: {title}\ndescription: {title} page\n{trust}---\n\n{body}\n",
                encoding="utf-8",
            )
        return b

    def test_if_does_not_match_verified_and_trust_frontmatter_is_inert(self):
        with tempfile.TemporaryDirectory() as td:
            old = self._bundle(Path(td) / "old", "verified: false\ngenerated: true\n")
            new = self._bundle(Path(td) / "new", "generated:\n  by: sac/capture\n  at: 2026-12-08T00:00:00Z\n")
            for q in ("what if the retry budget fails", "retry budget"):
                a = search(old, q, use_rg=False)
                b = search(new, q, use_rg=False)
                self.assertEqual(
                    [(r["path"], r["score"]) for r in a["results"]],
                    [(r["path"], r["score"]) for r in b["results"]],
                    q,
                )
            # stop words alone match nothing; "log" never matches "catalog"/"dialog"
            self.assertEqual(search(old, "if the and", use_rg=False)["count"], 0)
            self.assertEqual(search(old, "log", use_rg=False)["count"], 0)
            self.assertEqual(search(old, "verified", use_rg=False)["count"], 0)

    def test_score_does_not_depend_on_other_query_words(self):
        """Corpus-wide statistics: adding a word that matches other pages does
        not change the score contribution of the words a page matches."""
        with tempfile.TemporaryDirectory() as td:
            b = self._bundle(Path(td), "")
            one = {r["path"]: r["score"] for r in search(b, "retry", use_rg=False)["results"]}
            two = {r["path"]: r["score"] for r in search(b, "retry catalog", use_rg=False)["results"]}
            for path, sc in one.items():
                self.assertAlmostEqual(two[path], sc, places=4)


    def test_bad_or_missing_bundle_is_an_error(self):
        """#406: search never falls back to another folder (such as
        sample-knowledge) and never answers from a missing bundle."""
        import subprocess
        script = Path(__file__).resolve().parents[1] / "scripts" / "sac_search.py"
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty, True)
        (empty / "sample-knowledge").mkdir()
        (empty / "sample-knowledge" / "index.md").write_text("---\ntitle: S\n---\n")
        for args in (["--repo", str(empty)], ["--bundle", str(empty / "nowhere")]):
            proc = subprocess.run([sys.executable, str(script), "anything", *args],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1, (args, proc.stdout, proc.stderr))
            self.assertIn("bundle not found", proc.stderr)

class TestRankWeights(unittest.TestCase):
    """#406 lab score (L1): test pages stay out of the statistics unless the
    query is about tests, and the page named for a word outranks a long page
    that mentions it in passing."""

    def page(self, name, title, body, test=False):
        f = self.b / "components" / f"{name}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        extra = "test_code: true\n" if test else ""
        f.write_text(f"---\ntype: Component\ntitle: {title}\n{extra}---\n\n{body}\n", encoding="utf-8")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.b = self.tmp / "knowledge"
        filler = " ".join(f"word{i}" for i in range(80))
        self.page("ledger", "Ledger", "Stores postings.")
        self.page("ops", "Nightly operations", f"{filler} ledger {filler} ledger check {filler}")

    def scores(self, q):
        return {Path(r["path"]).stem: r["score"] for r in search(self.b, q, use_rg=False)["results"]}

    def test_title_page_first(self):
        got = [Path(r["path"]).stem for r in search(self.b, "ledger", use_rg=False)["results"]]
        self.assertEqual(got[0], "ledger", got)

    def test_test_pages_do_not_change_scores(self):
        before = self.scores("ledger postings")
        for i in range(5):
            self.page(f"test_ledger_{i}", f"test ledger {i}", "ledger ledger postings " * 20, test=True)
        self.assertEqual(self.scores("ledger postings"), before)
        self.assertIn("test_ledger_0", self.scores("ledger test"))


class TestStemCollapse(unittest.TestCase):
    """#406 lab score (L6): words that share a Porter2 stem count once."""

    def test_folded_words_score_like_one(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        b = tmp / "knowledge"
        for name, title, body in (("a", "Alpha", "code review notes"), ("b", "Beta", "release plan")):
            f = b / "components" / f"{name}.md"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"---\ntype: Component\ntitle: {title}\n---\n\n{body}\n", encoding="utf-8")
        one = search(b, "code", use_rg=False)["results"][0]["score"]
        two = search(b, "coding code", use_rg=False)["results"][0]["score"]
        self.assertEqual(one, two)


class TestReferenceTokens(unittest.TestCase):
    """#406 IF-reference probe: a ticket reference (IF-123) is one token matched
    whole; its letter part is not dropped as the stop word "if"."""

    PAGES = {
        "if-ref": ("Payment retry rollout for IF-123", "IF-123 raises the payment gateway retry timeout from 5 to 15 seconds."),
        "if-word": ("Gateway fallback rule", "Retry the payment gateway call if it times out, and stop if it fails three times."),
        "if-substr": ("Notify verified users of config diff", "Notify verified users when the configuration diff is ready. Specify the identifier."),
        "if-near-id": ("Refund export IF-1234", "IF-1234 adds a nightly refund export. It does not touch payment retries."),
        "other-ref": ("Docs fix PR-123", "PR-123 fixes a typo in the README."),
        "if-split": ("Batch row check", "Reject the batch if 123 rows or more fail validation."),
    }

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.b = self.tmp / "knowledge"
        for pid, (title, body) in self.PAGES.items():
            f = self.b / "components" / f"{pid}.md"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"---\ntype: Component\ntitle: {title}\ndescription: {title}\n"
                         f"verified:\n  by: human:test\n  at: 2026-12-08T00:00:00Z\n---\n\n{body}\n", encoding="utf-8")

    def ids(self, q):
        return [Path(r["path"]).stem for r in search(self.b, q, use_rg=False)["results"]]

    def test_reference_found_first_and_matched_whole(self):
        for q in ("IF-123", "What does IF-123 change?", "IF-123 payment retry timeout"):
            got = self.ids(q)
            self.assertEqual(got[0], "if-ref", (q, got))
        got = self.ids("IF-123")
        for bad in ("if-near-id", "other-ref", "if-split", "if-word", "if-substr"):
            self.assertNotIn(bad, got)

    def test_plain_if_and_absent_reference_return_nothing(self):
        self.assertEqual(self.ids("if"), [])
        self.assertEqual(self.ids("IF-999"), [])
        self.assertEqual(self.ids("what happens if the gateway times out"),
                         self.ids("what happens the gateway times out"))
        self.assertNotIn("if-substr", self.ids("if"))

class TestStemmingAndWholeWords(unittest.TestCase):
    """Porter2 stemming on both sides, whole words only, identifiers intact."""

    # Frozen Porter2 stems (snowballstemmer 2.2.0). A change here changes ranking.
    FROZEN = {
        "table": "tabl", "tables": "tabl", "pipelines": "pipelin", "classes": "class",
        "process": "process", "processes": "process", "created": "creat", "creating": "creat",
        "queries": "queri", "sources": "sourc", "caches": "cach", "used": "use",
        "running": "run", "statuses": "status", "databases": "databas", "scheduled": "schedul",
        "logging": "log", "catalog": "catalog", "notify": "notifi", "diff": "diff",
    }
    PAIRS = [("table", "tables"), ("pipeline", "pipelines"), ("class", "classes"),
             ("process", "processes"), ("create", "created"), ("query", "queries"),
             ("source", "sources"), ("cache", "caches"), ("use", "used"), ("run", "running"),
             ("database", "databases"), ("status", "statuses"), ("schedule", "scheduled")]

    def test_frozen_porter2_stems(self):
        import okf_stem
        for word, want in self.FROZEN.items():
            self.assertEqual(okf_stem.stem(word), want, word)

    def test_inflections_share_one_token(self):
        from sac_search import tokenize
        for a, b in self.PAIRS:
            self.assertEqual(tokenize(a), tokenize(b), (a, b))

    def test_stop_and_short_words_never_become_tokens(self):
        from sac_search import _query_terms, tokenize
        self.assertEqual(tokenize("if it is a"), [])
        self.assertEqual(_query_terms("what if"), [])

    def test_identifiers_survive_stemming_and_stop_words(self):
        from sac_search import ident_tokens
        toks = ident_tokens("ChapterGenerator MAX_RETRIES = 5 foo.bar.baz aggregate_responses")
        for t in ("chaptergenerator", "max_retries", "5", "foo.bar.baz", "foo.bar",
                  "aggregate_responses", "chapter", "generat", "max", "retri", "respons"):
            self.assertIn(t, toks, t)

    def _bundle(self, tmp: Path) -> Path:
        b = tmp / "knowledge"
        pages = {
            "components/notifier.md": ("Notifier", "Sends notify events and computes a diff of the tables."),
            "components/gate.md": ("Gate", "Runs if the pipeline was created."),
            "components/writer.md": ("Writer", "Writes the catalog and the dialog strings."),
        }
        for rel, (title, body) in pages.items():
            f = b / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"---\ntype: Component\ntitle: {title}\ndescription: {title} page\n---\n\n{body}\n",
                         encoding="utf-8")
        return b

    def test_search_if_never_matches_notify_or_diff(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._bundle(Path(td))
            for engine in (False, None):
                self.assertEqual(search(b, "if", use_rg=engine)["count"], 0)
                self.assertEqual(search(b, "ie", use_rg=engine)["count"], 0)
                self.assertEqual(search(b, "tif", use_rg=engine)["count"], 0)

    def test_search_matches_inflected_forms(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._bundle(Path(td))
            hits = [r["path"] for r in search(b, "table", use_rg=False)["results"]]
            self.assertEqual(hits, ["components/notifier.md"])
            hits = [r["path"] for r in search(b, "pipelines creation", use_rg=False)["results"]]
            self.assertEqual(hits[:1], ["components/gate.md"])


if __name__ == "__main__":
    unittest.main()
