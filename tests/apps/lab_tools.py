"""A lab pack's own Python action, for the tests."""

from steposaurus.actions import Setting, action


@action("scale-by", "Multiply a column by a number", shape="table",
        settings={"column": Setting("column", "the column", required=True),
                  "factor": Setting("number", "by how much", 2)},
        columns={"scaled": None})
def scale_by(t, s, ctx):
    out = t.copy()
    out.df["scaled"] = out.df[s["column"]] * s["factor"]
    return out
