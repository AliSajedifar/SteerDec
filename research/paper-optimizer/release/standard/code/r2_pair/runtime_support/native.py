from .profile import ROOT
from .contract import decode
from steerdec.medium_capacity import NativeVocabulary
class Gate:
    def __init__(self,library):
        self.vocab=NativeVocabulary(library,ROOT/'tokenizer/vocabulary-only.gguf',decode((ROOT/'tokenizer/BINDING.json').read_bytes()))
        self.identity=self.vocab.identity
    def close(self):self.vocab.close()
