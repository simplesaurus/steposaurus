"""stego_cwl builds the same command lines as CWL's reference runner.

The expected commands are the ones the CWL User Guide shows cwltool running
(https://www.commonwl.org/user_guide/topics/inputs.html).
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))
import stego_cwl  # noqa: E402
from stego_cwl import CWLError, command_line  # noqa: E402


def run(tool, job, base=Path(".")):
    return command_line(tool, job, "/out", "/tmp", base)


class UserGuideExamples(unittest.TestCase):
    def test_inp_cwl(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "whale.txt").write_text("")
            tool = {
                "baseCommand": "echo",
                "inputs": {
                    "example_flag": {"type": "boolean", "inputBinding": {"position": 1, "prefix": "-f"}},
                    "example_string": {"type": "string", "inputBinding": {"position": 3, "prefix": "--example-string"}},
                    "example_int": {"type": "int", "inputBinding": {"position": 2, "prefix": "-i", "separate": False}},
                    "example_file": {"type": "File?", "inputBinding": {"prefix": "--file=", "separate": False, "position": 4}},
                },
            }
            job = {"example_flag": True, "example_string": "hello", "example_int": 42,
                   "example_file": {"class": "File", "path": "whale.txt"}}
            whale = str(Path(d, "whale.txt").resolve())
            self.assertEqual(run(tool, job, Path(d)),
                             ["echo", "-f", "-i42", "--example-string", "hello", f"--file={whale}"])
            # An optional file left out leaves nothing on the command line.
            del job["example_file"]
            self.assertEqual(run(tool, job, Path(d)), ["echo", "-f", "-i42", "--example-string", "hello"])

    def test_array_inputs(self):
        tool = {
            "baseCommand": "echo",
            "inputs": {
                "filesA": {"type": "string[]", "inputBinding": {"prefix": "-A", "position": 1}},
                "filesB": {"type": {"type": "array", "items": "string",
                                    "inputBinding": {"prefix": "-B=", "separate": False}},
                           "inputBinding": {"position": 2}},
                "filesC": {"type": "string[]", "inputBinding": {"prefix": "-C=", "itemSeparator": ",",
                                                                "separate": False, "position": 4}},
            },
        }
        job = {"filesA": ["one", "two", "three"], "filesB": ["four", "five", "six"],
               "filesC": ["seven", "eight", "nine"]}
        # filesB's binding is on the array's items, which the runner doesn't support yet.
        with self.assertRaises(CWLError):
            stego_cwl.command_line(tool, job, "/o", "/t", Path("."))
        del tool["inputs"]["filesB"], job["filesB"]
        self.assertEqual(run(tool, job), ["echo", "-A", "one", "two", "three", "-C=seven,eight,nine"])


class Subset(unittest.TestCase):
    def test_false_flag_and_defaults(self):
        tool = {"baseCommand": ["tool", "sub"],
                "arguments": ["--fixed", {"prefix": "--tmp", "valueFrom": "$(runtime.tmpdir)"}],
                "inputs": {"quiet": {"type": "boolean", "inputBinding": {"prefix": "-q"}},
                           "n": {"type": "int", "default": 15, "inputBinding": {"prefix": "-n"}}}}
        self.assertEqual(run(tool, {"quiet": False}), ["tool", "sub", "--fixed", "--tmp", "/tmp", "-n", "15"])

    def test_file_references(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "r1.fastq").write_text("")
            tool = {"baseCommand": "x",
                    "arguments": [{"prefix": "--out", "valueFrom": "$(inputs.reads.nameroot).trimmed"}],
                    "inputs": {"reads": {"type": "File", "inputBinding": {"prefix": "--in"}}}}
            cmd = run(tool, {"reads": {"class": "File", "path": "r1.fastq"}}, Path(d))
            self.assertEqual(cmd[:3], ["x", "--out", "r1.trimmed"])

    def test_refuses_javascript_and_missing_inputs(self):
        tool = {"baseCommand": "x", "arguments": [{"valueFrom": "$(inputs.a.length + 1)"}],
                "inputs": {"a": {"type": "string"}}}
        with self.assertRaises(CWLError):
            run(tool, {"a": "b"})
        with self.assertRaises(CWLError):
            run({"baseCommand": "x", "inputs": {"a": "string"}}, {})


if __name__ == "__main__":
    unittest.main()
