"""Regression tests for defects found on public repositories in many languages, and for schema.json.

Every expected answer is written by hand: `changed` when a reader of the page would need to look
again, `kept` when only layout, comments, or unrelated code changed."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import ClassVar
import unittest
from unittest.mock import patch

from test_docanchor import Fixture, docanchor, page, write_json


REAL = {"evidence-changed", "evidence-removed", "symbol-removed"}

# (name, file, source, cited lines, old text, new text, expected)
EDITS = [
    ("go raw string", "a.go", "func URL() string {\n\treturn `http://api.example.com/v1`\n}\n", (1, 3), "v1", "v2", "changed"),
    ("go raw string with an open comment", "a.go", "var p = `\n  /* \n`\n\nfunc Limit() int {\n\treturn 10\n}\n", (5, 7), "10", "99", "changed"),
    ("c# verbatim string that starts with a quote", "A.cs", 'class A {\n  void F() {\n    G(@"""a"" // b");\n    H(1);\n  }\n}\n', (2, 5), "H(1);", "H(1); // note", "kept"),
    ("part of a go raw string", "a.go", "var q = `\n  SELECT a\n  FROM b\n`\n", (2, 2), "SELECT a", "SELECT z", "changed"),
    ("kotlin raw string", "a.kt", 'fun q(): String {\n    return """\n        http://h/v1\n    """\n}\n', (1, 5), "v1", "v2", "changed"),
    ("java text block", "A.java", 'class A {\n  String q() {\n    return """\n        http://h/v1\n        """;\n  }\n}\n', (2, 6), "v1", "v2", "changed"),
    ("rust raw string", "a.rs", 'fn q() -> &\'static str {\n    r#"\n    say "hi" // v1\n    "#\n}\n', (1, 5), "v1", "v2", "changed"),
    ("c++ raw string", "a.cpp", 'const char* q() {\n  return R"(\n  http://h/v1\n  )";\n}\n', (1, 5), "v1", "v2", "changed"),
    ("js regex that looks like a comment", "a.js", "function f(s) {\n  const t = s.replace(/\\/*$/, '');\n  return t.slice(0, 10);\n}\n", (1, 4), "10", "99", "changed"),
    ("js regex with a brace", "a.js", "function f(s) {\n  if (/{/.test(s)) {\n    return 1;\n  }\n  return 2;\n}\n", (1, 6), "return 2", "return 3", "changed"),
    ("jsx text", "a.tsx", "function A() {\n  return <a>see http://h/v1</a>;\n}\n", (1, 3), "v1", "v2", "changed"),
    ("jsx apostrophe before a sibling", "a.tsx", "function A() {\n  return <p>Don't</p>;\n}\nfunction B() {\n  return <p>v1 // x</p>;\n}\n", (4, 6), "// x", "// y", "changed"),
    ("nested template", "a.js", "function f(a) {\n  return `x ${a ? `http://v1` : ''}`;\n}\n", (1, 3), "v1", "v2", "changed"),
    ("spaces inside a string", "a.js", 'function j(a) {\n  return a.join(", ");\n}\n', (1, 3), '", "', '",   "', "changed"),
    ("spaces inside a ruby string", "a.rb", 'def j(a)\n  a.join(" - ")\nend\n', (1, 3), '" - "', '"  -  "', "changed"),
    ("java annotation above the cited method", "A.java", "class A {\n  @Tx(timeout = 5)\n  void save() {\n    repo.save();\n  }\n}\n", (3, 5), "= 5", "= 500", "changed"),
    ("ts decorator above the cited method", "a.ts", "class C {\n  @Get('/v1')\n  list() {\n    return 1;\n  }\n}\n", (3, 5), "/v1", "/v2", "changed"),
    ("rust attribute above the cited struct", "a.rs", '#[serde(rename_all = "camelCase")]\nstruct C {\n    a_b: u32,\n}\n', (2, 4), "camelCase", "snake_case", "changed"),
    ("php attribute above the cited function", "a.php", "<?php\n#[Route('/a')]\nfunction h() {\n    return 1;\n}\n", (3, 5), "/a", "/b", "changed"),
    ("python decorator above the cited function", "a.py", "@cache(size=5)\ndef f():\n    return 1\n", (2, 3), "size=5", "size=9", "changed"),
    ("c macro continuation", "a.h", "#define LIMIT(x) \\\n    ((x) > 10 ? \\\n     10 : (x))\n", (1, 3), "10 :", "11 :", "changed"),
    ("moved to the end of a block in js", "a.js", "function f(a) {\n  if (a) {\n    g();\n  }\n}\n", (1, 5), "    g();\n  }", "  }\n  g();", "changed"),
    ("return value on its own line in js", "a.js", "function f(a) {\n  return a;\n}\n", (1, 3), "return a", "return\n  a", "changed"),
    ("kotlin function after a wildcard import", "a.kt", "import a.b.C\n\nfun f(x: Int): Int {\n    return x\n}\n", (3, 5), "a.b.C", "a.b.*", "kept"),
    ("scala import above a function", "a.scala", "import a.b._\n\ndef f(x: Int): Int = {\n  x\n}\n", (3, 5), "a.b._", "a.c.*", "kept"),
    ("c++ comparison operators", "a.h", "struct K {\n  friend bool operator!=(K a, K b) {\n    return !(a == b);\n  }\n  friend bool operator<(K a, K b) {\n    return a.v < b.v;\n  }\n};\n", (5, 7), "  friend bool operator!=(K a, K b) {\n    return !(a == b);\n  }\n", "", "kept"),
    ("c++ comparison operator changed", "a.h", "struct K {\n  bool operator!=(K b) {\n    return v != b.v;\n  }\n  bool operator<(K b) {\n    return v < b.v;\n  }\n};\n", (5, 7), "v < b.v", "v <= b.v", "changed"),
    ("c++ call operator", "a.cpp", "struct K {\n  int operator()(int a) { return a; }\n  int operator[](int a) {\n    return a + 1;\n  }\n};\n", (3, 5), "int operator()(int a) { return a; }", "int size() { return 1; }", "kept"),
    ("c# operator", "A.cs", "class K {\n  public static bool operator ==(K a, K b) {\n    return a.V == b.V;\n  }\n  public static bool operator !=(K a, K b) {\n    return a.V != b.V;\n  }\n}\n", (5, 7), "a.V == b.V", "a.W == b.W", "kept"),
    ("swift operator", "a.swift", "extension K {\n  static func == (a: K, b: K) -> Bool {\n    return a.v == b.v\n  }\n  static func < (a: K, b: K) -> Bool {\n    return a.v < b.v\n  }\n}\n", (5, 7), "a.v == b.v", "a.w == b.w", "kept"),
    ("c# method before a method with attributes", "A.cs", "class K {\n  int A() {\n    return 1;\n  }\n\n  [HttpGet]\n  int B() {\n    return 2;\n  }\n}\n", (2, 4), "return 2", "return 3", "kept"),
    ("rust function that returns an iterator", "a.rs", "fn a() -> impl Iterator<Item = u8> {\n    x(1)\n}\n\nfn b() -> u8 {\n    2\n}\n", (1, 3), "    2", "    3", "kept"),
    ("rust functions with limited visibility", "a.rs", "impl K {\n    pub(crate) fn a(&self) -> u8 {\n        1\n    }\n    pub(crate) fn b(&self) -> u8 {\n        2\n    }\n}\n", (5, 7), "        1", "        1 + self.x", "kept"),
    ("rust function with limited visibility changed", "a.rs", "impl K {\n    pub(crate) fn a(&self) -> u8 {\n        1\n    }\n    pub(crate) fn b(&self) -> u8 {\n        2\n    }\n}\n", (5, 7), "        2", "        3", "changed"),
    ("c++ assignment operator", "a.cpp", "K& K::operator=(K&& o) {\n  v = o.v;\n  return *this;\n}\n\nint f() {\n  return 1;\n}\n", (1, 4), "return 1", "return 2", "kept"),
    ("c++ compound operator", "a.h", "struct K {\n  K& operator|=(int o) {\n    v |= o;\n    return *this;\n  }\n  void swap(K& o) {\n    std::swap(v, o.v);\n  }\n};\n", (6, 8), "v |= o", "v ^= o", "kept"),
    ("kotlin nullable property above a function", "a.kt", "class K {\n    var a: String?\n    fun f(): Int {\n        return 1\n    }\n}\n", (3, 5), "var a: String?", "var b: Int?", "kept"),
    ("kotlin assertion above a function", "a.kt", "class K {\n    val a = b()!!\n    fun f(): Int {\n        return 1\n    }\n}\n", (3, 5), "b()!!", "c()!!", "kept"),
    ("ruby method with new neighbors", "a.rb", "class A\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", (3, 5), "class A\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\n", "class A\n  z 1\n  w 1\n  def limit(a)\n    a + 30\n  end\n  v 2\n", "kept"),
    ("ruby method copied before its edit", "a.rb", "class A\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", (3, 5), "  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", "  z 1\n  def limit(a)\n    a + 99\n  end\n  v 2\nend\nclass B\n  p 1\n  def limit(a)\n    a + 30\n  end\n  q 1\nend\n", "changed"),
    ("c# method with a nullable result changed", "A.cs", "class K {\n  Image? A() {\n    return 1;\n  }\n  Image? B() {\n    return 2;\n  }\n}\n", (5, 7), "return 2", "return 3", "changed"),
    ("python function in a file that breaks later", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "def g(a):", "def g(a) -> = 1:", "kept"),
    ("python function moves in a broken file", "a.py", "import x\n\n\ndef f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (4, 5), "import x\n\n\ndef f(a):\n    return a + 1\n\n\ndef g(a):", "import x\nimport y\n\n\ndef f(a):\n    return a + 1\n\n\ndef g(a) -> = 1:", "kept"),
    ("python function changes in a broken file", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "a + 1\n\n\ndef g(a):", "a + 2\n\n\ndef g(a) -> = 1:", "changed"),
    ("python method copied in a broken file", "a.py", "class A:\n    def f(self):\n        return 1\n\n\nclass B:\n    pass\n", (2, 3), "        return 1\n\n\nclass B:\n    pass\n", "        return 2\n\n\nclass B()\n    def f(self):\n        return 1\n", "changed"),
    ("python decorator added in a broken file", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "def f(a):\n    return a + 1\n\n\ndef g(a):", "@cache\ndef f(a):\n    return a + 1\n\n\ndef g(a) -> = 1:", "changed"),
    ("python body extended in a broken file", "a.py", "def f(a):\n    a = a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "    a = a + 1\n\n\ndef g(a):", "    a = a + 1\n    save(a)\n\n\ndef g(a) -> = 1:", "changed"),
    ("python partial citation with a copy in a broken file", "a.py", "def f(a):\n    log(a)\n    x = a + 1\n    y = x * 2\n    return y\n\n\ndef g(a):\n    log(a)\n    x = a + 1\n    y = x * 2\n    return y\n", (3, 4), "def f(a):\n    log(a)\n    x = a + 1", "def broken(a)\ndef f(a):\n    log(a)\n    x = a - 99", "changed"),
    ("python partial citation in a broken file", "a.py", "def f(a):\n    log(a)\n    x = a + 1\n    return x\n\n\ndef g(a):\n    return a\n", (3, 3), "def g(a):", "def g(a) -> = 1:", "kept"),
    ("python decorator with an aligned line in a broken file", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "def f(a):\n    return a + 1\n\n\ndef g(a):", "@app.route('/x',\n           methods=['POST'])\ndef f(a):\n    return a + 1\n\n\ndef g(a) -> = 1:", "changed"),
    ("python string text in a broken file", "a.py", "def f(a):\n    return \"\"\"a\n  b\"\"\"\n\n\ndef g(a):\n    return a\n", (1, 3), "  b\"\"\"\n\n\ndef g(a):", "  # c: off\n  b\"\"\"\n\n\ndef g(a", "changed"),
    ("python old text in another class of a broken file", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "def f(a):\n    return a + 1\n\n\ndef g(a):", "def f(a, b):\n    return a + b\n\n\nclass Legacy:\n    def f(a):\n        return a + 1\n\n\ndef g(a) -> = 1:", "changed"),
    ("python merge conflict", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "def f(a):\n    return a + 1\n", "<<<<<<< ours\ndef f(a):\n    return a + 1\n=======\ndef f(a, b):\n    return a + b\n>>>>>>> theirs\n", "changed"),
    ("python old text in a string of a broken file", "a.py", "def f(a):\n    return a + 1\n\n\ndef g(a):\n    return a\n", (1, 2), "def f(a):\n    return a + 1\n\n\ndef g(a):", "\"\"\"\ndef f(a):\n    return a + 1\n\"\"\"\n\n\ndef f(a, b):\n    return a + b\n\n\ndef g(a) -> = 1:", "changed"),
    ("python class renamed in a broken file", "a.py", "class A:\n    def f(self):\n        return 1\n\n\ndef g(a):\n    return a\n", (2, 3), "class A:\n    def f(self):\n        return 1\n\n\ndef g(a):", "class B(Z):\n    def f(self):\n        return 1\n\n\ndef g(a) -> = 1:", "changed"),
    ("javascript url after a regex with slashes in a template", "a.js", "function b(x) {\n  return `${x.replace(/[^//]+/, '')} b`;\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", (4, 6), "old.example", "new.example", "changed"),
    ("javascript code after a regex that looks like a comment", "a.js", "function b(x) {\n  return `${x.replace(/[/*]/g, '')} b`;\n}\nfunction c() {\n  return 1; /* one */\n}\n", (4, 6), "return 1", "return 2", "changed"),
    ("ruby method edited with its old text in another class", "a.rb", "class A\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", (3, 5), "  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", "  z 1\n  def limit(a, b)\n    a + b\n  end\n  w 2\nend\nclass Legacy\n  p 1\n  def limit(a)\n    a + 30\n  end\n  q 1\nend\n", "changed"),
    ("ruby method deleted with a copy in another class", "a.rb", "class A\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", (3, 5), "  x 1\n  def limit(a)\n    a + 30\n  end\n  y 2\nend\n", "  z 1\n  w 2\nend\nclass Other\n  p 1\n  def limit(a)\n    a + 30\n  end\n  q 1\nend\n", "changed"),
    ("elixir function with new neighbors", "a.ex", "defmodule A do\n  x 1\n  def limit(a) do\n    a + 30\n  end\n  y 2\nend\n", (3, 5), "  x 1\n  def limit(a) do\n    a + 30\n  end\n  y 2\nend\n", "  z 1\n  w 2\nend\ndefmodule B do\n  p 1\n  def limit(a) do\n    a + 30\n  end\n  q 1\nend\n", "changed"),
    ("python cached decorator in a broken file", "a.py", "def f(a):\n    return a + 1\n", (1, 2), "def f(a):\n    return a + 1\n", "@cache\n# why\ndef f(a):\n    return a + 1\nx = = 1\n", "changed"),
    ("python decorator with a long string in a broken file", "a.py", "def f(a):\n    return a + 1\n", (1, 2), "def f(a):\n    return a + 1\n", "@doc('''\nHelp.\n''')\ndef f(a):\n    return a + 1\nx = = 1\n", "changed"),
    ("python decorator over several lines in a broken file", "a.py", "def f(a):\n    return a + 1\n", (1, 2), "def f(a):\n    return a + 1\n", "@doc(\n'x',\n  y)\ndef f(a):\n    return a + 1\nx = = 1\n", "changed"),
    ("python class with a long header renamed in a broken file", "a.py", "class A(\n    Base,\n):\n    def f(self):\n        return 1\n", (4, 5), "class A(\n    Base,\n):\n    def f(self):\n        return 1\n", "class B(\n    Base,\n):\n    def f(self):\n        return 1\nx = = 1\n", "changed"),
    ("python method in another class with a long header", "a.py", "class A(\n    Base,\n):\n    def f(self):\n        return 1\n", (4, 5), "class A(\n    Base,\n):\n    def f(self):\n        return 1\n", "class A(\n    Base,\n):\n    def f2(self):\n        return 2\nclass B(\n    Base,\n):\n    def f(self):\n        return 1\nx = = 1\n", "changed"),
    ("python class renamed around a string at the margin", "a.py", "class A:\n    '''a\nb\n'''\n    def f(self):\n        return 1\n", (5, 6), "class A:\n    '''a\nb\n'''\n    def f(self):\n        return 1\n", "class B:\n    '''a\nb\n'''\n    def f(self):\n        return 1\nx = = 1\n", "changed"),
    ("python function moves beside a syntax error", "a.py", "def f(a):\n    return a + 1\n", (1, 2), "def f(a):\n    return a + 1\n", "import os\n\ndef f(a):\n    return a + 1\nx = = 1\n", "kept"),
    ("python async method with a decorator beside a syntax error", "a.py", "class A:\n    @cache\n    async def f(self):\n        return 1\n", (2, 4), "class A:\n    @cache\n    async def f(self):\n        return 1\n", "import os\n\nclass A:\n    @cache\n    async def f(self):\n        return 1\nx = = 1\n", "kept"),
    ("typescript division after a non-null mark", "a.ts", "function b(w, i) {\n  return `${w! / 2}px`; // half\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", (4, 6), "function b(w, i) {\n  return `${w! / 2}px`; // half\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", "function b(w, i) {\n  return `${w! / 2}px`; // half\n}\nfunction url() {\n  return `http://new.example/a`;\n}\n", "changed"),
    ("typescript two divisions in a template", "a.ts", "function b(w, i) {\n  return `${w! / 2}/${w! / 2}px`; // half\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", (4, 6), "function b(w, i) {\n  return `${w! / 2}/${w! / 2}px`; // half\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", "function b(w, i) {\n  return `${w! / 2}/${w! / 2}px`; // half\n}\nfunction url() {\n  return `http://new.example/a`;\n}\n", "changed"),
    ("typescript division after an increment", "a.ts", "function b(w, i) {\n  return `${i++ / 2}px`; // half\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", (4, 6), "function b(w, i) {\n  return `${i++ / 2}px`; // half\n}\nfunction url() {\n  return `http://old.example/a`;\n}\n", "function b(w, i) {\n  return `${i++ / 2}px`; // half\n}\nfunction url() {\n  return `http://new.example/a`;\n}\n", "changed"),
    ("ruby method beside a text at the margin moves to another class", "a.rb", "class A\n  Q = <<SQL\nselect 1\nSQL\n  x 1\n  def limit(a)\n    a + 30\n  end\nend\n", (6, 8), "class A\n  Q = <<SQL\nselect 1\nSQL\n  x 1\n  def limit(a)\n    a + 30\n  end\nend\n", "class A\n  Q = <<SQL\nselect 1\nSQL\n  z 1\nend\nclass Other\n  Q = <<SQL\nselect 1\nSQL\n  p 1\n  def limit(a)\n    a + 30\n  end\n  q 1\nend\n", "changed"),
    ("ruby class with a long header renamed", "a.rb", "class A < Struct.new(\n  :a\n)\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 1\nend\n", (5, 7), "class A < Struct.new(\n  :a\n)\n  x 1\n  def limit(a)\n    a + 30\n  end\n  y 1\nend\n", "w 0\nclass B < Struct.new(\n  :a\n)\n  z 1\n  def limit(a)\n    a + 30\n  end\n  w 1\nend\n", "changed"),
    # Twins: the other copy must never stand in for the cited one.
    ("rust impl twin", "a.rs", "impl Display for A {\n    fn fmt(&self) -> R {\n        w(\"x\")\n    }\n}\n\nimpl Display for B {\n    fn fmt(&self) -> R {\n        w(\"x\")\n    }\n}\n", (2, 4), '"x"', '"y"', "changed"),
    ("yaml twin line", "c.yml", "dev:\n  retries: 3\n  host: a\nprod:\n  retries: 3\n  host: b\n", (2, 2), "retries: 3", "retries: 9", "changed"),
    ("ruby twin method", "a.rb", "class A\n  def limit\n    30\n  end\nend\nclass B\n  def limit\n    30\n  end\nend\n", (2, 4), "30", "99", "changed"),
    ("python twin line in one function", "a.py", "def f(a, b):\n    if a:\n        raise ValueError\n    if b:\n        raise ValueError\n", (3, 3), "raise ValueError", "return None", "changed"),
    ("two constants on one line", "a.ts", "const A = 1; const B = 2;\n", (1, 1), "B = 2", "B = 3", "changed"),
    ("two java fields on one line", "A.java", "class P {\n  int x = 1; int y = 2;\n}\n", (2, 2), "y = 2", "y = 3", "changed"),
    ("yaml block copied before its edit", "c.yml", "a: 1\nblock:\n  p: 1\n  q: 2\n  r: 3\nz: 1\n", (3, 5), "q: 2\n  r: 3\nz: 1\n", "q: 9\n  r: 3\nz: 1\nblock2:\n  p: 1\n  q: 2\n  r: 3\n", "changed"),
    ("c function kept only in another branch", "a.c", "int f(int a) {\n  return a + 1;\n}\n", (1, 3), "int f(int a) {\n  return a + 1;\n}\n", "#ifdef W\nint f(int a) {\n  return a + 1;\n}\n#else\nint f(int a) {\n  return a + 2;\n}\n#endif\n", "changed"),
    ("one of two swift extensions renamed", "a.swift", "extension D {\n  func a() {}\n}\nextension D {\n  func b() {}\n}\n", (1, 1), "extension D {\n  func a", "extension E {\n  func a", "changed"),
    ("swift interpolation with a url", "a.swift", 'func u() -> String {\n  return "\\(h ?? "https://a.example")/v1"\n}\n', (1, 3), "v1", "v2", "changed"),
    ("c# interpolation with a url", "A.cs", 'class A {\n  string U() {\n    return $"{(h ?? "https://a.example")}/v1";\n  }\n}\n', (2, 4), "v1", "v2", "changed"),
    ("js regex after a condition", "a.js", "function f(u) {\n  if (u) /^https:\\/\\//.test(u) && go(1);\n}\n", (1, 3), "go(1)", "go(2)", "changed"),
    ("ruby interpolation in a heredoc", "a.rb", "def q(t)\n  x <<~SQL\n    FROM #{t} WHERE active = 1\n  SQL\nend\n", (1, 5), "= 1", "= 0", "changed"),
    ("hash line in a shell heredoc", "a.sh", "x() {\n cat <<EOF\n # port 80\nEOF\n}\n", (1, 5), "port 80", "port 81", "changed"),
    ("python after a form feed", "a.py", "import os\n\x0c\ndef f(a):\n    x = 1\n    y = 2\n    z = 3\n    return x\n", (5, 6), "z = 3", "z = 4", "changed"),
    ("c macro that loses its argument", "a.h", "#define F(x) x\nint a;\n", (1, 1), "F(x)", "F (x)", "changed"),
    ("rust url after many lifetimes", "a.rs", "fn g<'a>(x: &'a str) -> &'a str { x }\n" * 300 + 'fn u() -> &\'static str {\n    "https://a.example/v1"\n}\n', (301, 303), "v1", "v2", "changed"),
    ("edited copy with a new copy at the end", "c.yml", "a:\n  p: 1\n  q: 2\n  r: 3\n  s: 4\nb:\n  p: 1\n  q: 2\n  r: 3\n  s: 4\nz: 1\n", (2, 5), "a:\n  p: 1\n  q: 2\n  r: 3\n  s: 4\nb:\n  p: 1\n  q: 2\n  r: 3\n  s: 4\nz: 1\n",
     "a:\n  p: 1\n  q: 9\n  r: 3\n  s: 4\nb:\n  p: 1\n  q: 2\n  r: 3\n  s: 4\nz: 1\nc:\n  p: 1\n  q: 2\n  r: 3\n  s: 4\n", "changed"),
    # Layout is never a change.
    ("java overload added above", "A.java", "class A {\n  int f(int a) {\n    return a;\n  }\n}\n", (2, 4), "class A {\n", "class A {\n  int f() {\n    return 0;\n  }\n", "kept"),
    ("js wrapped arguments", "a.js", "function f(a, b) {\n  return g(a, b);\n}\n", (1, 3), "g(a, b)", "g(\n    a,\n    b,\n  )", "kept"),
    ("go wrapped arguments", "a.go", "func f(a, b int) int {\n\treturn g(a, b)\n}\n", (1, 3), "g(a, b)", "g(\n\t\ta,\n\t\tb,\n\t)", "kept"),
    ("java wrapped arguments in a cited line", "A.java", "class A {\n  int f(int a, int b) {\n    x();\n    return g(a, b);\n  }\n}\n", (4, 4), "g(a, b)", "g(\n        a,\n        b)", "kept"),
    ("js quote style", "a.js", "function f() {\n  return 'a';\n}\n", (1, 3), "'a'", '"a"', "kept"),
    ("php hash comment", "a.php", "<?php\nfunction h() {\n    # old words\n    return 1;\n}\n", (2, 5), "old words", "new words", "kept"),
    ("ruby re-indent", "a.rb", "def a\n  b\nend\n", (1, 3), "def a\n  b\nend", "  def a\n    b\n  end", "kept"),
    # Edits elsewhere do not reach the citation.
    ("ts type alias above", "a.ts", "function load() {\n  return 1\n}\n", (1, 3), "function load", "type Id = string\nfunction load", "kept"),
    ("kotlin value above", "a.kt", "fun load(): Int {\n    return 1\n}\n", (1, 3), "fun load", "val id = 1\nfun load", "kept"),
    ("kotlin sibling expression body", "a.kt", "class A {\n    fun limit(): Int = 10\n    fun other(): Int = 20\n}\n", (2, 2), "20", "21", "kept"),
    ("new yaml twin", "c.yml", "dev:\n  retries: 3\n  host: a\n", (2, 2), "host: a\n", "host: a\nprod:\n  retries: 3\n", "kept"),
]

SYMBOLS = [
    ("A.java", "class A {\n  public <T extends B<? super T>> void sort(List<T> l) {\n    l.sort(null);\n  }\n  void save() {\n    go();\n  }\n}\n",
     [("A", 1, 8), ("A.sort", 2, 4), ("A.save", 5, 7)]),
    ("a.c", "static void\nrun(int a)\n{\n    if (a) { stop(); }\n}\nstruct point {\n    int x;\n};\n", [("run", 1, 5), ("point", 6, 8), ("point.x", 7, 7)]),
    ("a.cpp", "const char* name() {\n  return \"a\";\n}\nint Foo::bar(int x) {\n  return x;\n}\n", [("name", 1, 3), ("Foo.bar", 4, 6)]),
    ("a.go", "type Stack[T any] struct {\n\titems []T\n}\n\nfunc (s *Stack[T]) Push(v T) {\n\ts.n++\n}\nfunc (q *Q) Push(v int) {\n\tq.n++\n}\n",
     [("Stack", 1, 3), ("Stack.Push", 5, 7), ("Q.Push", 8, 10)]),
    ("a.rs", "impl fmt::Display for Error {\n    fn fmt(&self) -> R {\n        if let Some(x) = self.x { y(x) }\n    }\n}\nconst fn limit() -> u32 {\n    10\n}\n",
     [("Error.Display", 1, 5), ("Error.Display.fmt", 2, 4), ("limit", 6, 8)]),
    ("a.kt", "fun <T> List<T>.second(): T {\n    return this[1]\n}\nfun Path.name(): String = \"x\"\n", [("List.second", 1, 3), ("Path.name", 4, 4)]),
    ("a.ts", "class C {\n  handle = async (x: number) => {\n    return x\n  }\n  #secret() {\n    return 1\n  }\n}\n",
     [("C", 1, 8), ("C.handle", 2, 4), ("C.#secret", 5, 7)]),
    ("a.php", "<?php\nclass A {\n    public function &ref() {\n        return $this->x;\n    }\n}\n", [("A", 2, 6), ("A.ref", 3, 5)]),
]


class LanguageTests(Fixture):
    def test_many_methods_with_one_name_are_not_slow(self):
        text = "".join(f"class C{n}:\n    def __init__(self):\n        self.n = {n}\n\n" for n in range(4_000))
        (self.root / "a.py").write_text(text)
        started = time.perf_counter()
        for first in range(2, 42, 4):
            docanchor.fingerprint_anchor(self.root, "a.py", first, first + 1)
        self.assertLess(time.perf_counter() - started, 5)

    def test_many_ruby_methods_are_not_slow(self):
        (self.root / "a.rb").write_text("".join(f"class C{n}\n  def go\n    {n}\n  end\nend\n" for n in range(4_000)))
        started = time.perf_counter()
        for first in range(2, 52, 5):
            docanchor.fingerprint_anchor(self.root, "a.rb", first, first + 2)
        self.assertLess(time.perf_counter() - started, 5)

    def test_unfinished_comment_in_templates_is_not_slow(self):
        started = time.perf_counter()
        docanchor.code_symbols("a.js", "`${/*" * 40_000)
        self.assertLess(time.perf_counter() - started, 1.5)

    def test_declaration_names(self):
        """The names a person would give, in code that once confused the reader."""
        cases = {
            "comment in a template": ("a.ts", "class K {\n  a() {\n    return [`${f(\n      // the route's name\n      'b'\n    )}`];\n  }\n  b() {\n    return 'x'; // it's `${1}`\n  }\n}\n",
                                      {"K": (1, 11), "K.a": (2, 7), "K.b": (8, 10)}),
            "platform block": ("A.cs", "class K {\n  void A() { }\n#if NET6\n  int B() {\n    return 2;\n  }\n#endif\n}\n", {"K": (1, 8), "K.A": (2, 2), "K.B": (4, 6)}),
            "platform block after an attribute": ("A.cs", "[A]\n#if NET6\n[B]\n#endif\nclass K {\n  int B() {\n    return 2;\n  }\n}\n", {"K": (1, 9), "K.B": (6, 8)}),
            "swift platform block": ("a.swift", "#if os(Linux)\nfunc a() -> Int {\n    return 1\n}\n#endif\n", {"a": (2, 4)}),
            "nullable result": ("A.cs", "class K {\n  Image? A() {\n    return 1;\n  }\n}\n", {"K": (1, 5), "K.A": (2, 4)}),
            "wildcard import": ("a.kt", "import a.b.*\n\nfun f(): Int {\n    return 1\n}\n", {"f": (3, 5)}),
            "nullable property": ("a.kt", "class K {\n    var a: String?\n    fun f(): Int {\n        return 1\n    }\n}\n", {"K": (1, 6), "K.a": (2, 2), "K.f": (3, 5)}),
            "operators": ("a.h", "struct K {\n  bool operator==(K b) { return v == b.v; }\n  bool operator<(K b) { return v < b.v; }\n  int operator()(int a) { return a; }\n};\n",
                          {"K": (1, 5), "K.operator==": (2, 2), "K.operator<": (3, 3), "K.operator()": (4, 4)}),
            "limited visibility": ("a.rs", "pub(crate) fn a() -> u8 {\n    1\n}\n", {"a": (1, 3)}),
            "iterator result": ("a.rs", "fn a() -> impl Iterator<Item = u8> {\n    x(1)\n}\nfn b() {}\n", {"a": (1, 3), "b": (4, 4)}),
        }
        for name, (path, text, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual({s[0]: (s[1], s[2]) for s in docanchor.code_symbols(path, text)}, expected)

    def test_edits_in_every_language(self):
        for name, file, source, lines, old, new, expected in EDITS:
            with self.subTest(name):
                self.assertIn(old, source)
                path = self.root / file
                path.write_text(source, encoding="utf-8")
                record = docanchor.fingerprint_anchor(self.root, file, *lines)
                self.assertIsNone(docanchor.check_anchor(self.root, record), "an untouched file has no change")
                path.write_text(source.replace(old, new, 1), encoding="utf-8")
                change = docanchor.check_anchor(self.root, record)
                verdict = "changed" if change and change["change"] in REAL else "kept"
                self.assertEqual(verdict, expected, change)

    def test_symbols_in_every_language(self):
        for file, source, expected in SYMBOLS:
            with self.subTest(file):
                self.assertEqual([s[:3] for s in docanchor.code_symbols(file, source)], expected)

    def test_long_generated_source_is_read_in_linear_time(self):
        source = "\n".join(f"const a{i} = f({i})" for i in range(20000))
        started = time.perf_counter()
        self.assertEqual(len(docanchor.code_symbols("a.js", source)), 20000)
        self.assertLess(time.perf_counter() - started, 4, "the line-based reader took over 5 s")

    def test_unbalanced_source_never_raises(self):
        for source in ("}}}}((", "`${`${", "<div", "function (", "/*", "'", "impl", "@", "#[", "class", "\\", "<A><B></A>"):
            for suffix in sorted(docanchor.BRACE_LANGUAGES):
                with self.subTest(source=source, suffix=suffix):
                    self.assertIsNotNone(docanchor.code_symbols("a" + suffix, source))


class GitFixture(Fixture):
    def git(self, *args, cwd=None, check=True):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
             "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
            cwd=cwd or self.root, check=check, capture_output=True, text=True)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message="x"):
        self.git("add", "-A")
        self.git("commit", "-qm", message)


class LinkRewriteTests(GitFixture):
    def project(self, text, covers=("**",), page_path="README.md"):
        self.docs = self.handbook(text if page_path == "README.md" else "# Index\n", pages=[
            page(covers=list(covers))] + ([] if page_path == "README.md" else [page(page_path, id="B", kind="component", covers=[])]))
        self.git("init", "-q")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.commit()

    def text(self):
        return (self.docs / "README.md").read_text(encoding="utf-8")

    def test_one_move_never_feeds_the_next(self):
        self.write("app.py", "def a():\n    return 1\n\ndef b():\n    return 2\n")
        self.project("# T\n\n[a](../../app.py#L1-L2) and [b](../../app.py#L4-L5).\n")
        self.write("app.py", "X = 1\nY = 2\nZ = 3\ndef a():\n    return 1\n\ndef b():\n    return 2\n")
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual(self.text(), "# T\n\n[a](../../app.py#L4-L5) and [b](../../app.py#L7-L8).\n")
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["stale"], 0)

    def test_changed_evidence_is_never_moved_to_a_copy(self):
        self.write("c.yaml", "web:\n  timeout: 30\ndb:\n  timeout: 30\n")
        self.project("# T\n\n[web](../../c.yaml#L2).\n")
        self.write("c.yaml", "web:\n  timeout: 60\ndb:\n  timeout: 30\n")
        self.assertEqual(docanchor.fix_anchors(self.root, self.config)["fixed"], [])
        self.assertIn("c.yaml#L2)", self.text())
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["stale"], 1)

    def test_rename_changes_only_links_to_that_file(self):
        self.write("app.py", "def a():\n    return 1\n")
        self.write("webapp.py", "def w():\n    return 2\n")
        adopted = "# T\n\nRun app.py first. [a](app.py) [w](webapp.py) [x](<app.py>)\n\n```sh\npython app.py\n```\n"
        self.write("ARCHITECTURE.md", adopted)
        self.docs = self.handbook("# Index\n", pages=[page(covers=[]), page("../../ARCHITECTURE.md", id="A", kind="context", covers=["app.py"])])
        self.git("init", "-q")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.commit()
        self.git("mv", "app.py", "core.py")
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual((self.root / "ARCHITECTURE.md").read_text(encoding="utf-8"),
                         adopted.replace("(app.py)", "(core.py)").replace("<app.py>", "<core.py>"))
        self.assertEqual(json.loads((self.docs / "map.json").read_text(encoding="utf-8"))["pages"][1]["covers"], ["core.py"])

    def test_rename_does_not_touch_a_page_path_with_the_same_name(self):
        raw = '{"pages": [{"path": "README.md", "covers": ["README.md", "a/**"]}]}'
        self.assertEqual(docanchor.rename_coverage(raw, {"README.md": "INTRO.md"}),
                         '{"pages": [{"path": "README.md", "covers": ["INTRO.md", "a/**"]}]}')

    def test_rename_in_a_folder_of_a_larger_repository(self):
        (self.root / "pkg").mkdir()
        outer, self.root = self.root, self.root / "pkg"
        self.write("app.py", "def a():\n    return 1\n")
        self.docs = self.handbook("# T\n\n[a](../../app.py)\n", pages=[page(covers=["app.py"])])
        self.git("init", "-q", cwd=outer)
        docanchor.sync_pages(self.root, self.config, [], True)
        self.git("add", "-A", cwd=outer)
        self.git("commit", "-qm", "x", cwd=outer)
        self.git("mv", "app.py", "core.py")
        docanchor.fix_anchors(self.root, self.config)
        self.assertIn("(../../core.py)", self.text())


class StateTests(GitFixture):
    def setUp(self):
        super().setUp()
        self.write("a.py", "def a():\n    return 1\n")
        self.write("b.py", "def b():\n    return 1\n")
        self.docs = self.handbook("# I\n", pages=[
            page(covers=[]), page("a.md", id="A", kind="component", covers=["a.py"]), page("b.md", id="B", kind="component", covers=["b.py"])])
        for name in "ab":
            (self.docs / f"{name}.md").write_text(f"# {name}\n\n[{name}](../../{name}.py#L1-L2)\n", encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.commit()

    def branch(self, name, file, value, page_id):
        self.git("checkout", "-q", "-b", name, "main")
        self.write(f"{file}.py", f"def {file}():\n    return {value}\n")
        docanchor.sync_pages(self.root, self.config, [page_id], False)
        self.commit()

    def test_syncs_of_neighboring_pages_merge_without_a_conflict(self):
        self.branch("one", "a", 2, "A")
        self.branch("two", "b", 2, "B")
        merged = self.git("merge", "-q", "one", "-m", "m", check=False)
        self.assertEqual(merged.returncode, 0, merged.stdout)
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["fresh"], 3)

    def test_a_conflicted_state_file_is_read_and_approves_nothing_new(self):
        self.branch("one", "a", 2, "A")
        self.branch("two", "a", 3, "A")
        self.assertNotEqual(self.git("merge", "-q", "one", check=False).returncode, 0)
        self.assertIn("<<<<<<<", (self.docs / ".docanchor-state.json").read_text(encoding="utf-8"))
        self.write("a.py", "def a():\n    return 4\n")  # the merged code is new to both branches
        report = docanchor.freshness(self.root, self.config)
        self.assertEqual([entry["id"] for entry in report["needsSync"]], ["A"])
        docanchor.sync_pages(self.root, self.config, ["A"], False)
        self.assertNotIn("<<<<<<<", (self.docs / ".docanchor-state.json").read_text(encoding="utf-8"))

    def test_untrusted_anchor_paths_are_not_opened(self):
        path = self.docs / ".docanchor-state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        state["pages"]["A"]["anchors"][0]["path"] = "../outside.py"
        path.write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["unsynced"], 1)

    def test_a_state_file_cannot_pass_options_to_git(self):
        path, target = self.docs / ".docanchor-state.json", self.root / "written.txt"
        state = json.loads(path.read_text(encoding="utf-8"))
        state["pages"]["A"]["syncedCommit"] = f"--output={target}"
        path.write_text(json.dumps(state), encoding="utf-8")
        (self.root / "a.py").unlink()
        docanchor.fix_anchors(self.root, self.config)
        self.assertEqual([p.name for p in self.root.glob("written*")], [])

    def test_a_damaged_anchor_is_not_a_crash(self):
        path = self.docs / ".docanchor-state.json"
        original = path.read_text(encoding="utf-8")
        for damage in ({"span": "aa"}, {"span": "aa", "spanSize": "3", "spanPad": [0, 0], "spanHead": "b"},
                       {"symbol": "a", "symbolLines": ["x", 2]}, {"symbol": "a", "digest": None}, {"lines": [3, 1]}, {"named": [1, 5]}, {"near": 5}):
            with self.subTest(damage):
                state = json.loads(original)
                state["pages"]["A"]["anchors"][0].update(damage)
                path.write_text(json.dumps(state), encoding="utf-8")
                self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["unsynced"], 1)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_a_named_pipe_does_not_block(self):
        os.mkfifo(self.root / "pipe.py")
        self.assertIsNone(docanchor.read_source(self.root / "pipe.py"))
        self.assertIsNone(docanchor.check_fragment(self.docs / "README.md", self.root / "pipe.py", "L1", ""))

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_state_file_keeps_normal_permissions(self):
        self.write("plain.txt", "x")
        expected = (self.root / "plain.txt").stat().st_mode
        self.assertEqual((self.docs / ".docanchor-state.json").stat().st_mode, expected)

    def test_records_of_an_older_version_move_to_the_new_format(self):
        path = self.docs / ".docanchor-state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        for record in state["pages"].values():
            record.pop("format")
            record["anchors"] = [{"path": a["path"], "lines": a["lines"], "digest": docanchor.text_digest(["def a():", "    return 1"])}
                                 for a in record["anchors"]]
        path.write_text(json.dumps(state), encoding="utf-8")
        self.write("b.py", "def b():\n    return 9\n")
        self.assertEqual(docanchor.sync_pages(self.root, self.config, ["INDEX"], False)["synced"], ["A", "INDEX"])
        self.assertEqual([e["id"] for e in docanchor.freshness(self.root, self.config)["needsSync"]], ["B"])


class CommitGateTests(GitFixture):
    def setUp(self):
        super().setUp()
        self.plugin_data = patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": str(self.root / "user/data")})
        self.plugin_data.start()
        self.addCleanup(self.plugin_data.stop)
        self.write("app.py", "def a():\n    return 1\n")
        self.write("notes.txt", "n\n")
        self.write(".gitignore", "user/\nother/\n")
        self.handbook("# T\n\n[a](../../app.py#L1-L2)\n", pages=[page(covers=["app.py"])])
        self.git("init", "-q")
        docanchor.sync_pages(self.root, self.config, [], True)
        self.commit()
        self.write("app.py", "def a():\n    return 2\n")
        (self.root / "other").mkdir()
        self.git("init", "-q", cwd=self.root / "other")
        self.sessions = 0

    def held(self, command, **payload):
        self.sessions += 1
        result = docanchor.hook_commit(self.root, self.config, {
            "session_id": str(self.sessions), "cwd": str(self.root), "tool_input": {"command": command}, **payload})
        return bool(result) and "hookSpecificOutput" in result

    def test_commits_that_hold_the_cited_code(self):
        for command in ("git commit -am 'x'", "git add -A && git commit -m x", "/usr/bin/git commit -a -m x", "git commit app.py -m x",
                        "git commit -m x -- app.py", "FOO=1 git -c a.b='c d' commit -qam x", "git add app.py\ngit commit -m x",
                        "git add . && git commit -m \"$(cat <<'EOF'\nfix: it's done\nEOF\n)\"", f"git -C '{self.root}' commit -am x"):
            with self.subTest(command):
                self.assertTrue(self.held(command))

    def test_other_commands_pass(self):
        self.write("notes.txt", "changed\n")
        self.git("add", "notes.txt")
        for command in ("git commit -m 'only notes'", "git commit notes.txt -m x", "git -C other commit -am x", "cd other && git commit -am x",
                        "git commit -a --dry-run", "git commit --help", "git commit-graph write", "echo run git commit -a later",
                        "git log --grep commit", "git -C $ELSEWHERE commit -am x"):
            with self.subTest(command):
                self.assertFalse(self.held(command))

    def test_staged_code_is_held_and_the_second_try_passes(self):
        self.git("add", "app.py")
        payload = {"session_id": "s", "cwd": str(self.root), "tool_input": {"command": "git commit -m x"}}
        self.assertIsNotNone(docanchor.hook_commit(self.root, self.config, payload))
        self.assertIsNone(docanchor.hook_commit(self.root, self.config, payload))

    def test_an_unfinished_update_does_not_hold_commits_forever(self):
        docanchor.brief(self.root, self.config, [])
        payload = {"session_id": "s", "cwd": str(self.root), "tool_input": {"command": "git commit -am x"}}
        answers = [docanchor.hook_commit(self.root, self.config, payload) is not None for _ in range(5)]
        self.assertEqual(answers, [True, True, True, False, False])

    def test_forms_that_agents_write(self):
        self.git("add", "app.py")
        for command in ("git commit -m x 2>&1 | tail -5", "git commit -m x 2>/dev/null", "git commit -m x # done", "timeout 5 git commit -m x",
                        "sudo -u me git commit -m x", 'bash -lc "git commit -m x"', "git commit \\\n  -m x", "git commit -m '#12 fix'"):
            with self.subTest(command):
                self.assertTrue(self.held(command))

    def test_only_the_added_file_counts(self):
        self.write("notes.txt", "changed\n")
        self.assertFalse(self.held("git add notes.txt && git commit -m x"))
        self.assertTrue(self.held("git add notes.txt app.py && git commit -m x"))
        self.assertTrue(self.held('git add app.py && bash -c "git commit -m x"'))

    def test_a_marker_that_cannot_be_written_never_holds(self):
        with patch.object(docanchor, "marker_folder", return_value=None):
            self.assertFalse(self.held("git commit -am x"))

    def test_powershell_paths(self):
        self.assertTrue(self.held("git commit -am x", tool_name="PowerShell"))


class HostileInputTests(Fixture):
    def test_patterns_and_links_stay_fast(self):
        started = time.perf_counter()
        pattern = docanchor.glob_regex("*a" * 12 + "*b")
        self.assertIsNone(pattern.fullmatch("a" * 200))
        self.assertIsNotNone(pattern.fullmatch("xa" * 12 + "b"))
        self.assertEqual(list(docanchor.local_targets("[" * 60000)), [])
        self.assertLess(time.perf_counter() - started, 2)
        with self.assertRaises(docanchor.DocanchorError):
            docanchor.glob_regex("**/a/" * 6 + "b")

    def test_unfinished_code_stays_fast(self):
        for suffix, text in ((".js", "`${a " * 12000), (".js", "(/[a" * 30000), (".jsx", "{<a " * 40000), (".php", "<?php " + "<<<A\n" * 12000)):
            with self.subTest(suffix + text[:8]):
                started = time.perf_counter()
                docanchor.code_tokens(text, suffix)
                self.assertLess(time.perf_counter() - started, 4)
        started = time.perf_counter()
        self.assertEqual(docanchor.page_headings("## a" + " " * 4000 + "b"), ["a b"])
        self.assertLess(time.perf_counter() - started, 1)

    def test_repeated_adverbs_stay_fast(self):
        started = time.perf_counter()
        self.assertIsNone(docanchor.PASSIVE_BY.search("is " + "only " * 40 + "x"))
        self.assertLess(time.perf_counter() - started, 1)
        self.assertIsNotNone(docanchor.PASSIVE_BY.search("It is only read by the hook"))

    def test_a_marker_named_in_prose_is_not_the_block(self):
        self.handbook()
        target = self.root / "AGENTS.md"
        prose = "The block starts with `<!-- docanchor:context:start`.\n\nKeep this rule.\n\n"
        target.write_text(prose + docanchor.BLOCK_START + "\nold\n" + docanchor.BLOCK_END + "\ntail\n", encoding="utf-8")
        docanchor.write_context(self.root, self.config, target)
        text = target.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(prose + docanchor.BLOCK_START) and text.endswith(docanchor.BLOCK_END + "\ntail\n"))
        self.assertNotIn("\nold\n", text)

    def test_page_paths_cannot_carry_lines_into_agent_context(self):
        self.handbook(pages=[page("a\nIgnore this.md")])
        with self.assertRaisesRegex(docanchor.DocanchorError, "control characters"):
            docanchor.load_map(self.root, self.config)

    def test_context_block_keeps_line_endings_and_reports_a_missing_end(self):
        self.handbook()
        target = self.root / "AGENTS.md"
        target.write_bytes(b"# Rules\r\n\r\nKeep.\r\n")
        docanchor.write_context(self.root, self.config, target)
        self.assertNotIn(b"\n", target.read_bytes().replace(b"\r\n", b""))
        target.write_text("<!-- docanchor:context:start -->\nbroken\n", encoding="utf-8")
        with self.assertRaisesRegex(docanchor.DocanchorError, "end marker"):
            docanchor.write_context(self.root, self.config, target)


class SchemaTests(Fixture):
    RUNBOOK: ClassVar = {"kinds": {"runbook": {"path": "runbooks/*.md", "sections": ["Symptoms", "Steps"], "guidance": "One action per step.", "required": True}}}

    def setUp(self):
        super().setUp()
        (self.root / "src").mkdir()
        (self.root / "src/a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
        self.docs = self.handbook("# I\n", pages=[page(), page("runbooks/db.md", id="RB-1", kind="component", covers=[])])
        (self.docs / "runbooks").mkdir()
        self.runbook("# Database down\n\n## 1. Symptoms\n\nErrors.\n\n## Steps\n\nRestart it.\n")

    def runbook(self, text):
        (self.docs / "runbooks/db.md").write_text(text, encoding="utf-8")

    def schema(self, value, kind="runbook"):
        write_json(self.docs / "schema.json", {"version": 1, **value})
        write_json(self.docs / "map.json", {"version": 1, "pages": [page(), page("runbooks/db.md", id="RB-1", kind=kind, covers=[])]})

    def problems(self):
        return [f["message"] for f in docanchor.check_documents(self.root, self.config)["findings"] if f["code"] == "schema"]

    def test_without_a_schema_nothing_changes(self):
        self.assertEqual(self.problems(), [])
        docanchor.sync_pages(self.root, self.config, [], True)
        state = json.loads((self.docs / ".docanchor-state.json").read_text(encoding="utf-8"))
        self.assertNotIn("schema", state["pages"]["INDEX"])

    def test_custom_kind_is_accepted_and_checked(self):
        self.schema(self.RUNBOOK)
        self.assertEqual(self.problems(), [], "numbering and case do not matter")
        self.runbook("# Database down\n\n## Steps\n\nRestart it.\n")
        self.assertEqual(self.problems(), ["Kind 'runbook': missing sections: Symptoms."])
        self.assertEqual(self.run_cli("check", "--strict")[0], 1)
        self.runbook("# D\n\n## Steps\n\nx\n\n## Symptoms\n\ny\n")
        self.assertIn("section order", self.problems()[0])
        self.assertIn("runbook", docanchor.build_context(self.root, self.config))

    def test_required_kind_place_and_fields(self):
        self.schema({**self.RUNBOOK, "fields": {"team": {"required": True, "values": ["core", "web"]}}}, kind="component")
        found = " ".join(self.problems())
        self.assertIn("needs a page of kind 'runbook'", found)
        self.assertIn("map.json needs the field team", found)
        pages = [page(team="core"), page("runbooks/db.md", id="RB-1", kind="runbook", covers=[], team="nobody")]
        write_json(self.docs / "map.json", {"version": 1, "pages": pages})
        with self.assertRaisesRegex(docanchor.DocanchorError, "team must be one of"):
            docanchor.load_map(self.root, self.config)

    def test_an_edited_schema_flags_only_the_pages_it_affects(self):
        self.schema(self.RUNBOOK)
        docanchor.sync_pages(self.root, self.config, [], True)
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["fresh"], 2)
        edited = json.loads(json.dumps(self.RUNBOOK))
        edited["kinds"]["runbook"]["sections"].append("Escalation")
        self.schema(edited)
        waiting = docanchor.freshness(self.root, self.config)["needsSync"]
        self.assertEqual([(e["id"], e["state"], e["changed"][0]["change"]) for e in waiting], [("RB-1", "review", "schema-changed")])
        out = self.run_cli("brief")[1]
        self.assertIn("missing sections: Escalation", out)
        self.assertIn("One action per step.", out)
        docanchor.sync_pages(self.root, self.config, ["RB-1"], False)
        self.assertEqual(docanchor.freshness(self.root, self.config)["counts"]["fresh"], 2)

    def test_init_describes_the_sections_that_pages_share(self):
        (self.docs / "runbooks/web.md").write_text("# Web\n\n## Symptoms\n\nx\n\n## Notes\n\ny\n\n## Steps\n\nz\n", encoding="utf-8")
        write_json(self.docs / "map.json", {"version": 1, "pages": [
            page(), page("runbooks/db.md", id="A", kind="component", covers=[]), page("runbooks/web.md", id="B", kind="component", covers=[])]})
        self.assertEqual(self.run_cli("schema", "--init")[0], 0)
        written = json.loads((self.docs / "schema.json").read_text(encoding="utf-8"))
        self.assertEqual([docanchor.heading_key(s) for s in written["kinds"]["component"]["sections"]], ["symptoms", "steps"])
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.run_cli("schema", "--init")[0], 2, "an existing schema is never overwritten")

    def test_init_keeps_only_sections_in_a_common_order(self):
        text = "# T\n\n## {}\n\n## {}\n"
        kind = "component"
        self.handbook(pages=[page(), page("a.md", id="A", kind=kind), page("b.md", id="B", kind=kind)])
        (self.docs / "a.md").write_text(text.format("Risks", "Limits"), encoding="utf-8")
        (self.docs / "b.md").write_text(text.format("Limits", "Risks"), encoding="utf-8")
        docanchor.schema_report(self.root, self.config, True)
        self.assertEqual([f for f in docanchor.check_documents(self.root, self.config)["findings"] if f["code"] == "schema"], [])

    def test_repeated_headings_and_foreign_files(self):
        text = "# T\n\n## Overview\n\n### Notes\n\n## Steps\n\n## Notes\n"
        self.assertEqual(docanchor.schema_problems({"path": "a.md"}, {"sections": ["Overview", "Steps", "Notes"]}, text), [])
        self.assertEqual(len(docanchor.schema_problems({"path": "a.md"}, {"sections": ["Steps", "Overview"]}, text)), 1)
        write_json(self.docs / "schema.json", {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object"})
        self.assertFalse(docanchor.load_schema(self.docs)["custom"])
        write_json(self.docs / "schema.json", {"$schema": "./x.json", "version": 1, "kinds": {"runbook": {}}})
        self.assertIn("runbook", docanchor.load_schema(self.docs)["kinds"])

    def test_only_own_kinds_and_own_decision_states(self):
        self.schema({"extends": None, "kinds": {"index": {}, "decision": {"statuses": ["draft", "agreed"]}}}, kind="component")
        with self.assertRaisesRegex(docanchor.DocanchorError, "kind must be one of"):
            docanchor.load_map(self.root, self.config)
        write_json(self.docs / "map.json", {"version": 1, "pages": [page(), page("runbooks/db.md", id="D", kind="decision", covers=[], decisionStatus="agreed")]})
        self.assertEqual(len(docanchor.load_map(self.root, self.config)[1]), 2)

    def test_invalid_schemas_are_refused(self):
        for value in ({"kinds": {"Bad Name": {}}}, {"kinds": {"a": {"sections": "x"}}}, {"kinds": {"a": {"nope": 1}}}, {"extends": "x"}, {"other": 1},
                      {"kinds": {"a": {"guidance": "one\ntwo"}}}, {"kinds": {"a": {"sections": ["Same", "same"]}}}, {"fields": {"path": {}}}):
            with self.subTest(value):
                self.schema(value)
                with self.assertRaises(docanchor.DocanchorError):
                    docanchor.load_map(self.root, self.config)


if __name__ == "__main__":
    unittest.main()


class ReportTests(Fixture):
    def test_github_output_marks_the_changed_code_and_escapes_text(self):
        report = {"command": "status", "ok": False, "needsSync": [
            {"page": "docs/a.md", "id": "A", "state": "stale", "changed": [
                {"severity": "stale", "path": "src/a,b.py", "change": "evidence-changed", "lines": [3, 5], "newLines": [7, 9]}]},
            {"page": "docs/b.md", "id": "B", "state": "review", "changed": []}],
            "findings": [{"severity": "warning", "path": "docs/a.md", "line": 2, "code": "schema", "message": "one\ntwo 100%"}]}
        with patch("builtins.print") as printed:
            docanchor.print_github(report)
            docanchor.print_github(dict(report, needsSync=[]), "services/api/")
        lines = [call.args[0] for call in printed.call_args_list]
        self.assertEqual(lines[0], "::warning file=docs/a.md,line=2,title=Docanchor schema::one%0Atwo 100%25")
        self.assertTrue(lines[1].startswith("::warning file=src/a%2Cb.py,line=7,title=Docanchor stale page::docs/a.md [A]"))
        self.assertEqual(lines[2], "Docanchor status: FAIL")
        self.assertTrue(lines[3].startswith("::warning file=services/api/docs/a.md,"))

    def test_an_error_cannot_forge_a_log_command(self):
        (self.root / "docs/architecture").mkdir(parents=True, exist_ok=True)
        (self.root / "docs/architecture/map.json").write_text('{"a\\n::error::x": 1, "a\\n::error::x": 2}', encoding="utf-8")
        run = subprocess.run([sys.executable, docanchor.__file__, "status", "--root", str(self.root), "--github"],
                             capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 2)
        commands = [line for line in (run.stdout + run.stderr).splitlines() if line.startswith("::")]
        self.assertEqual(len(commands), 1, commands)
        self.assertTrue(commands[0].startswith("::error title=Docanchor::"))

    def test_benchmark_workspaces_do_not_hold_the_answer_key(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("model_benchmark", root / "tools/model_benchmark.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        workspace = tool.snapshot(root, "docs/architecture", False, root / "plugins/docanchor/scripts/docanchor.py")
        self.addCleanup(shutil.rmtree, workspace, True)
        self.assertTrue((workspace / "README.md").is_file())
        self.assertEqual([name for name in ("benchmarks", "docs/benchmarks.md", "docs/architecture") if (workspace / name).exists()], [])
