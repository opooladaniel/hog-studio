"""Makes src/hogstudio/speakers.onnx and speakers.json, the recipe that turns ModernBookNLP's weights into a small 4-bit model.
The weights themselves are never in this repository. The app downloads them and follows the recipe.

    pip install torch "transformers<6" safetensors onnx
    python packaging/build_speakers.py <folder with joint.safetensors and ModernBERT-large's config.json>"""
import io
import json
import struct
import sys
from pathlib import Path

import onnx
import torch
from onnx import TensorProto as T
from onnx import helper as h
from transformers import AttentionInterface, ModernBertConfig, ModernBertModel

src, out, BLOCK = Path(sys.argv[1]), Path(__file__).parent.parent / "src" / "hogstudio", 32
config = ModernBertConfig.from_pretrained(src)


def attention(module, q, k, v, mask=None, scaling=1., sliding_window=None, **_):
    """The same sums as ModernBERT's own attention. Two layers in three only look 64 pieces to either side, so those work
    in blocks of 64 with their neighbours, instead of comparing everything with everything and throwing most of it away."""
    if sliding_window is None:
        return (torch.softmax(q @ k.transpose(-1, -2) * scaling, -1) @ v).transpose(1, 2), None
    H, D, n, B = q.shape[1], q.shape[3], q.shape[2], NEAR
    blocks = (n + B - 1) // B
    more = blocks * B - n
    pad = torch.nn.functional.pad
    q = pad(q[0], (0, 0, 0, more)).reshape(H, -1, B, D)

    def around(x):
        x = pad(x[0], (0, 0, B, more + B)).reshape(x.shape[1], -1, B, x.shape[3])
        return torch.cat((x[:, :-2], x[:, 1:-1], x[:, 2:]), 2)
    k, v, real = around(k), around(v), around(torch.ones_like(q[:1, :, :, :1]).reshape(1, 1, -1, 1)[:, :, :n])
    near = (torch.arange(B).unsqueeze(1) + B - torch.arange(3 * B).unsqueeze(0)).abs() <= B
    scores = q @ k.transpose(-1, -2) * scaling - 1e4 * (1 - near.float()) - 1e4 * (1 - real.transpose(-1, -2))
    return (torch.softmax(scores, -1) @ v).reshape(1, H, -1, D)[:, :, :n].transpose(1, 2), None


NEAR = config.sliding_window
AttentionInterface.register("near", attention)
config._attn_implementation = "near"
size = config.hidden_size
NAMES = ["ids", "qs", "qe", "ms", "me"]


class Speakers(torch.nn.Module):
    """ModernBookNLP's joint scorer: every quotation against every mention, from the first and last piece of each."""
    def __init__(self):
        super().__init__()
        self.bert = ModernBertModel(config)
        self.proj = torch.nn.Sequential(torch.nn.Linear(size * 4, size * 2), torch.nn.BatchNorm1d(size * 2), torch.nn.GELU(), torch.nn.Linear(size * 2, 1))

    def forward(self, ids, qs, qe, ms, me):
        x = self.bert(input_ids=ids, attention_mask=dict(full_attention=None, sliding_attention=None)).last_hidden_state[0]
        q, m = torch.cat((x[qs], x[qe]), -1), torch.cat((x[ms], x[me]), -1)
        n, k = q.shape[0], m.shape[0]
        pairs = torch.cat((q.unsqueeze(1).expand(n, k, q.shape[1]), m.unsqueeze(0).expand(n, k, m.shape[1])), -1)
        return self.proj(pairs.reshape(-1, q.shape[1] * 2)).reshape(n, k)


net = Speakers().eval()
for p in net.parameters():
    p.data.normal_()                                          # equal weights would be merged by the exporter
ids = torch.arange(150).unsqueeze(0) + 100
example = (ids, torch.tensor([1, 9]), torch.tensor([5, 12]), torch.tensor([7, 8, 20]), torch.tensor([7, 8, 21]))
bare = io.BytesIO()
with torch.no_grad():
    torch.onnx.export(net, example, bare, input_names=NAMES, output_names=["s"], opset_version=17, dynamo=False, export_params=False, do_constant_folding=False,
                      dynamic_axes={"ids": {1: "n"}, "qs": {0: "q"}, "qe": {0: "q"}, "ms": {0: "m"}, "me": {0: "m"}})
model = onnx.load_from_string(bare.getvalue())
graph = model.graph
with open(src / "joint.safetensors", "rb") as f:
    have = json.loads(f.read(struct.unpack("<Q", f.read(8))[0]))
weights = {i.name for i in graph.input} - set(NAMES)
assert weights <= set(have), weights - set(have)
recipe, tensors, at = [], [], 0


def put(name, kind, shape, how, source, length):
    global at
    at += -at % 64
    x = T(name=name, data_type=kind, data_location=T.EXTERNAL)
    x.dims.extend(shape)
    for k, v in (("location", "speakers.bin"), ("offset", at), ("length", length)):
        x.external_data.add(key=k, value=str(v))
    tensors.append(x)
    recipe.append(dict(how=how, source=source, at=at, length=length))
    at += length


turned = {n.output[0]: n.input[0] for n in graph.node if n.op_type == "Transpose" and n.input[0] in weights}
nodes, done = [], set()
for n in graph.node:
    if n.op_type == "MatMul" and n.input[1] in turned or n.op_type == "Gemm" and n.input[1] in weights:
        w = turned.get(n.input[1], n.input[1])
        rows, cols = have[w]["shape"]
        blocks = -(-cols // BLOCK)
        put(w + ".q", T.UINT8, [rows, blocks, BLOCK // 2], "q4", w, rows * blocks * BLOCK // 2)
        put(w + ".s", T.FLOAT, [rows, blocks], "scale", w, rows * blocks * 4)
        to = n.output[0] + (".mm" if n.op_type == "Gemm" else "")
        nodes.append(h.make_node("MatMulNBits", [n.input[0], w + ".q", w + ".s"], [to], domain="com.microsoft", K=cols, N=rows, bits=4, block_size=BLOCK, accuracy_level=4))
        if n.op_type == "Gemm":
            nodes.append(h.make_node("Add", [to, n.input[2]], [n.output[0]]))
        done.add(w)
    elif n.op_type == "Gather" and n.input[0] in weights:
        w = n.input[0]
        put(w + ".h", T.FLOAT16, have[w]["shape"], "half", w, 2 * have[w]["shape"][0] * have[w]["shape"][1])
        nodes += [h.make_node("Gather", [w + ".h", n.input[1]], [n.output[0] + ".h"]), h.make_node("Cast", [n.output[0] + ".h"], [n.output[0]], to=T.FLOAT)]
        done.add(w)
    elif n.op_type == "Transpose" and n.output[0] in turned:
        continue
    else:
        nodes.append(n)
for w in sorted(weights - done):
    a, b = have[w]["data_offsets"]
    put(w, {"F32": T.FLOAT, "I64": T.INT64}[have[w]["dtype"]], have[w]["shape"], "same", w, b - a)
used = {x for n in nodes for x in n.input}
keep = [i for i in graph.input if i.name in NAMES]
for field, items in ((graph.input, keep), (graph.node, nodes), (graph.initializer, [t for t in tensors if t.name in used])):
    del field[:]
    field.extend(items)
model.opset_import.append(h.make_opsetid("com.microsoft", 1))
onnx.save(model, out / "speakers.onnx")
(out / "speakers.json").write_text(json.dumps(dict(size=at, parts=recipe)))
print(len(done), "weights shrunk,", round(at / 1e6), "MB")
