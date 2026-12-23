"""The game's own effect shaders: names, render state and GLSL ES 3 source of every variant.

    book = ShaderBook(store)                       reads assetbundle/shaders.assetbundle (831 shaders)
    shader = book.get(path_id, index)              one Shader object, from the shared bundle or an effect's own bundle
    shader.passes[k].program(keywords)             (vertex GLSL, fragment GLSL) of the variant for a material's keywords
    shader.passes[k].mask                          channels it writes, a number or a property name
    shader.passes[k].state                         {"src", "dst", "cull", "zwrite", "ztest"}: numbers or property names

The files hold Unity 2022.3 shaders with one change: a copy of the first variant (one LZ4 chunk per platform) is stored
ahead of the usual tables, and every other chunk is compressed with that first variant as its LZ4 dictionary.
"""
from functools import cached_property
import re
import struct

from lz4 import block

GLES3 = 9                                 # ShaderCompilerPlatform; its GpuProgramType is 4
GLES3_PROGRAM = 4
BUNDLE = "assetbundle/shaders.assetbundle"
NUMBERS = {"int": "i", "SInt32": "i", "unsigned int": "I", "UInt32": "I", "float": "f", "bool": "?", "UInt8": "B",
           "SInt8": "b", "char": "B", "UInt16": "H", "SInt16": "h", "unsigned short": "H", "short": "h", "SInt64": "q",
           "UInt64": "Q", "long long": "q", "unsigned long long": "Q", "FileSize": "Q", "Type*": "I", "double": "d"}


class _Reader:
    def __init__(self, data, at=0):
        self.data, self.at = data, at

    def number(self, code="I"):
        value, = struct.unpack_from("<" + code, self.data, self.at)
        self.at += struct.calcsize(code)
        return value

    def vector(self):
        count = self.number()
        values = struct.unpack_from(f"<{count}I", self.data, self.at)
        self.at += 4 * count
        return values

    def tree(self, node):
        """Value of a type tree node (UnityPy's reader needs the whole object to fit its layout; this one does not)."""
        children, aligned = node.m_Children, (node.m_MetaFlag or 0) & 0x4000
        if node.m_Type in NUMBERS and not children:
            value = self.number(NUMBERS[node.m_Type])
        elif node.m_Type == "string":
            size = self.number()
            value = self.data[self.at:self.at + size].decode("utf-8", "replace")
            self.at += size
            aligned = True
        elif children and children[0].m_Type == "Array":
            array, count = children[0], self.number()
            if count > len(self.data):
                raise ValueError("implausible array size in a shader")
            item = array.m_Children[1]
            if item.m_Type in ("UInt8", "char"):
                value = self.data[self.at:self.at + count]
                self.at += count
            else:
                value = [self.tree(item) for _ in range(count)]
            aligned = aligned or (array.m_MetaFlag or 0) & 0x4000
        else:
            value = {child.m_Name: self.tree(child) for child in children}
        if aligned:
            self.at = (self.at + 3) & ~3
        return value


class Pass:
    def __init__(self, shader, data):
        self.shader = shader
        state = data["m_State"]
        blend = state["rtBlend0"]

        def field(value):
            return value["name"] if value["name"] not in ("", "<noninit>") else value["val"]
        self.state = {"src": field(blend["srcBlend"]), "dst": field(blend["destBlend"]), "op": field(blend["blendOp"]),
                      "cull": field(state["culling"]), "zwrite": field(state["zWrite"]), "ztest": field(state["zTest"])}
        self.mask = field(blend["colMask"])              # channels it writes: 8 red, 4 green, 2 blue, 1 alpha
        self.variants = [(frozenset(shader.keywords[k] for k in sub["m_KeywordIndices"]) - {"_DUMMY"}, sub["m_BlobIndex"])
                         for tier in data["progVertex"]["m_PlayerSubPrograms"] for sub in tier
                         if sub["m_GpuProgramType"] == GLES3_PROGRAM]

    def program(self, keywords):
        """(vertex, fragment) source for the keywords a material turns on."""
        if not self.variants:
            raise ValueError(f"{self.shader.name} has no GLES 3 program")
        keywords = set(keywords)
        found = min(self.variants, key=lambda v: (len(v[0] - keywords) * 10 + len((keywords & self.shader.known) - v[0])))
        source = self.shader.source(found[1])
        parts = re.split(r"#ifdef (VERTEX|FRAGMENT)\n", source)
        return tuple(parts[parts.index(kind) + 1].rsplit("#endif", 1)[0] for kind in ("VERTEX", "FRAGMENT"))


class Shader:
    def __init__(self, raw, layout):
        self.raw = raw
        reader = _Reader(raw)
        reader.tree(next(c for c in layout.m_Children if c.m_Name == "m_Name"))
        form = reader.tree(next(c for c in layout.m_Children if c.m_Name == "m_ParsedForm"))
        self.at = reader.at
        self.name = form["m_Name"]
        self.keywords = form["m_KeywordNames"]
        self.known = set(self.keywords)
        self.defaults, self.textures = {}, {}
        for prop in form["m_PropInfo"]["m_Props"]:
            self.defaults[prop["m_Name"]] = [prop[f"m_DefValue[{k}]"] for k in range(4)]
            if prop["m_Type"] == 4:
                self.textures[prop["m_Name"]] = prop["m_DefTexture"]["m_DefaultName"]
        self.queue = None
        self.passes = []
        for sub in form["m_SubShaders"][:1]:
            tags = dict((k, v) if not isinstance(k, dict) else tuple(k.values()) for k, v in
                        (item if isinstance(item, tuple) else tuple(item.values()) for item in sub["m_Tags"]["tags"]))
            self.queue = tags.get("QUEUE") or tags.get("Queue")
            self.passes = [Pass(self, data) for data in sub["m_Passes"] if data["m_Type"] == 0]

    @cached_property
    def _chunks(self):
        reader = _Reader(self.raw, self.at)
        platforms, starts, packed, sizes = (reader.vector() for _ in range(4))
        length = reader.number()
        base, slot = reader.at, platforms.index(GLES3)
        first = block.decompress(self.raw[base + starts[slot]:base + starts[slot] + packed[slot]],
                                 uncompressed_size=sizes[slot])
        reader.at = (base + length + 3) & ~3
        tables = [[reader.vector() for _ in range(reader.number())][slot] for _ in range(3)]
        reader.number()
        return first, reader.at, list(zip(*tables))

    def _chunk(self, k):
        first, base, rows = self._chunks
        start, packed, size = rows[k]
        return block.decompress(self.raw[base + start:base + start + packed], uncompressed_size=size, dict=first) \
            if size else b""

    def source(self, blob):
        table = self._chunk(0)
        offset, size, segment = struct.unpack_from("<3I", table, 4 + 12 * blob)
        data = self._chunk(segment)[offset:offset + size]
        return data[data.index(b"#ifdef VERTEX"):].decode("utf-8", "replace")


class ShaderBook:
    def __init__(self, store):
        self.store, self.cache = store, {}
        self.objects = {}
        env, _ = store.bundle(BUNDLE)
        for entry in env.objects:
            if entry.type.name == "Shader":
                self.objects[entry.path_id] = entry
        self.layout = next(iter(self.objects.values()))._get_typetree_node()

    def get(self, path_id, index=None):
        if path_id not in self.cache:
            entry = self.objects.get(path_id)
            if entry is None and index is not None and (path_id, "Shader") in index.objects:
                entry = index.objects[path_id, "Shader"][0]
            self.cache[path_id] = Shader(entry.get_raw_data(), self.layout) if entry is not None else None
        return self.cache[path_id]
