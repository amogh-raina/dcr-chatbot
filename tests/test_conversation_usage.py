"""Usage metadata is numeric and optional; no provider/request objects are logged."""
import unittest
from types import SimpleNamespace
from dcrai.llm.retrieval_llm import _usage


class ConversationUsageTests(unittest.TestCase):
    def test_only_nonnegative_integer_token_counts_are_retained(self):
        response=SimpleNamespace(usage={'input_tokens':100,'output_tokens':12,'total_tokens':112,
                                       'request':'private','api_key':'private'})
        self.assertEqual(_usage(response),{'input_tokens':100,'output_tokens':12,'total_tokens':112})
        response.usage={'input_tokens':True,'output_tokens':-1,'total_tokens':'private'}
        self.assertEqual(_usage(response),{})

    def test_provider_object_and_missing_usage_are_supported(self):
        self.assertEqual(_usage(SimpleNamespace()),{})
        self.assertEqual(_usage(SimpleNamespace(usage=SimpleNamespace(input_tokens=20))),{'input_tokens':20})
