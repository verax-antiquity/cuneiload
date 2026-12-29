"""cuneiload: cuneiform texts from any source, in one set of tables.

    import cuneiload as cl
    cl.available("oracc")                                    # what can be loaded
    t = cl.load("oracc:rinap/rinap4", "oracc:saao/saa01")    # {'texts', 'words', 'lemmas', 'signs', 'sources'}
    cl.text.plain_text(t, "P224395", field="lemma")          # one text as plain lines
    cl.versions(t)                                           # what was loaded, to cite
"""
__version__ = "2.2.2.dev0"
from . import cdli, legacy, oracc, schema, text
from .api import SOURCES, available, batches, cached, load, register, versions
from .schema import validate
