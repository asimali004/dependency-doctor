from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from packaging.requirements import Requirement
from dependency_doctor.core import Distribution as D, Observation as O, diagnose, provable_conflict
from dependency_doctor.io import read_requirements, read_pyproject, load_inventory


def codes(report):
    return {issue.code for issue in report.findings}


class DiagnosisTests(unittest.TestCase):
    def test_transitive_conflict(self):
        report = diagnose([O("a", "root"), O("b", "root")],
            [D("a","1",requires_dist=("shared>=2",)), D("b","1",requires_dist=("shared<2",)), D("shared","2.1")])
        self.assertIn("constraint-conflict", codes(report))
        self.assertIn("installed-version-conflict", codes(report))
        self.assertEqual(report.checked_packages, ["a","b","shared"])
        issue = next(i for i in report.findings if i.code == "constraint-conflict")
        self.assertEqual(issue.sources, ["a 1: shared>=2","b 1: shared<2"])

    def test_markers_and_missing(self):
        report = diagnose([O('win-thing; sys_platform == "win32"', "root"), O("required", "root")],
            [], environment={"sys_platform":"linux"})
        self.assertEqual(report.checked_packages, ["required"])
        self.assertEqual(len(report.skipped_markers), 1)
        self.assertIn("missing-package", codes(report))

    def test_python_compatibility(self):
        report = diagnose([O("x","r")],[D("x","1",">=3.12")],
                           environment={"python_full_version":"3.11.8"})
        self.assertIn("python-incompatible", codes(report))
        self.assertEqual(report.environment["python_version"],"3.11")

    def test_extras_graph_cycle(self):
        report=diagnose([O("a[PDF]","r"),O("a","other")],
             [D("a","1",requires_dist=('b; extra == "pdf"',)),D("b","1",requires_dist=("a",))])
        self.assertEqual(report.checked_packages,["a","b"])
        self.assertEqual(report.to_dict()["summary"]["error"],0)

    def test_extras_later_can_activate_edges(self):
        report=diagnose([O("a","r"), O("trigger","r")],
            [D("a","1",requires_dist=('b; extra == "pdf"',)),
             D("trigger","1",requires_dist=("a[pdf]",)),D("b","1")])
        self.assertEqual(report.checked_packages,["a","b","trigger"])
        self.assertEqual(report.skipped_markers, [])

    def test_constraint_does_not_create_root(self):
        report=diagnose([O("pkg>=2","r")], [D("pkg","2.1")],
                       constraints=[O("pkg<2","c"),O("unused<1","c")])
        self.assertEqual(report.checked_packages,["pkg"])
        self.assertIn("constraint-conflict",codes(report))
        self.assertTrue(all(i.package!="unused" for i in report.findings))

    def test_direct_only(self):
        report=diagnose([O("a","r")],[D("a","1",requires_dist=("missing>=1",))],transitive=False)
        self.assertEqual(report.checked_packages,["a"])
        self.assertNotIn("missing-package",codes(report))

    def test_direct_reference_never_fetched(self):
        report=diagnose([O("pkg @ https://invalid.example/p.whl","r")],[D("pkg","1")])
        self.assertIn("direct-reference-unverified",codes(report))

    def test_normalized_names(self):
        report=diagnose([O("my-package>=1","r")],[D("My_Package","2")])
        self.assertEqual(report.to_dict()["summary"]["error"],0)

    def test_ambiguous_inventory(self):
        report=diagnose([O("pkg","r")],[D("pkg","1"),D("PKG","2")])
        self.assertIn("ambiguous-inventory",codes(report))

    def test_malformed_and_unknown_version(self):
        report=diagnose([O("x >> y","r"),O("y","r")],[D("y","foobar")])
        self.assertTrue({"malformed-requirement","invalid-installed-version"} <= codes(report))

    def test_conflict_proofs_and_local_label(self):
        yes = ["x==1.0,x>=2", "x>=2,x<2", "x==1.0+one,x==1.0+two","x==1.0,x!=1.0"]
        for pair in yes:
            with self.subTest(pair=pair):
                self.assertIsNotNone(provable_conflict(Requirement(x) for x in pair.split(",")))
        no = ["x==1.0,x!=1.0+foo","x>=2,x<=2","x==1.*,x>=2","x===custom,x>=2"]
        for pair in no:
            with self.subTest(pair=pair):
                self.assertIsNone(provable_conflict(Requirement(x) for x in pair.split(",")))

    def test_unreadable_python_spec(self):
        report=diagnose([O("x","r")],[D("x","1","not-a-specifier")])
        self.assertIn("invalid-python-metadata",codes(report))


class InputSafetyTests(unittest.TestCase):
    def test_directives_not_followed(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"requirements.txt"
            path.write_text("-r /sensitive/path\n--extra-index-url https://invalid.example\n-e evil\nvalid>=1 # comment\nasset @ https://invalid.example/asset.whl#sha256=abc\npin==1 --hash=sha256:a\n")
            obs, findings=read_requirements(path)
            self.assertEqual([o.requirement for o in obs],["valid>=1","asset @ https://invalid.example/asset.whl#sha256=abc"])
            self.assertEqual(len(findings),4)

    def test_pyproject_no_build_and_extras(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); path=root/"pyproject.toml"
            (root/"setup.py").write_text("raise RuntimeError('must not execute')")
            path.write_text('[project]\nname="test"\ndynamic=["dependencies"]\n[project.optional-dependencies]\ndocs=["sphinx>=5"]\n')
            obs, findings=read_pyproject(path,["docs","fake"])
            self.assertEqual([o.requirement for o in obs],["sphinx>=5"])
            self.assertEqual({i.code for i in findings},{"dynamic-metadata","unknown-extra"})

    def test_static_project_python_check(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"pyproject.toml"
            path.write_text('[project]\nname="demo"\nrequires-python=">=3.12"\ndependencies=["ok"]\n')
            obs, findings=read_pyproject(path,[],target_python="3.11.8")
            self.assertEqual([o.requirement for o in obs],["ok"])
            self.assertEqual([i.code for i in findings],["project-python-incompatible"])

    def test_inventory_evaluation_is_deterministic(self):
        root=Path(__file__).resolve().parents[1]
        ds, env=load_inventory(root/"examples/inventory.json")
        obs, issues=read_requirements(root/"examples/requirements.txt")
        r1=diagnose(obs,ds,environment=env,initial_findings=issues).to_dict()
        r2=diagnose(obs,ds,environment=env,initial_findings=issues).to_dict()
        self.assertEqual(r1,r2)
        self.assertEqual(r1["summary"],{"error":3,"warning":0,"info":0})

    def test_inventory_malformed(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"inventory.json"
            path.write_text('{"distributions":[{"name":"x","version":"1","requires_dist":"y"}]}')
            with self.assertRaises(ValueError):
                load_inventory(path)

    def test_cli_sample_and_exit_codes(self):
        root=Path(__file__).resolve().parents[1]
        run=subprocess.run([sys.executable,"-m","dependency_doctor","audit",
            "-r",str(root/"examples/requirements.txt"),"--inventory",str(root/"examples/inventory.json"),
            "--format","json"],capture_output=True,text=True)
        self.assertEqual(run.returncode,1,run.stderr)
        data=json.loads(run.stdout)
        self.assertEqual(data["summary"]["error"],3)
        self.assertFalse(data["passed"])
        self.assertEqual(len(data["checked_packages"]),5)

    def test_warning_strict_and_input_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); r=root/"requirements.txt"; m=root/"inventory.json"
            r.write_text("-r missing.txt\n");m.write_text('{"distributions":[]}')
            base=[sys.executable,"-m","dependency_doctor","audit","-r",str(r),"--inventory",str(m)]
            self.assertEqual(subprocess.run(base,capture_output=True).returncode,0)
            self.assertEqual(subprocess.run(base+["--strict"],capture_output=True).returncode,1)
            self.assertEqual(subprocess.run(base[:-1]+[str(root/"missing.json")],capture_output=True).returncode,2)


if __name__=="__main__":
    unittest.main()
