import asyncio
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from tbm_reference_mvp.intake import make_question

class QuestionDeadline(unittest.IsolatedAsyncioTestCase):
    async def test_slow_question_returns_reviewed_prompt_and_cancels_model_wait(self):
        class Slow:
            cancelled=False
            async def json_chat(self,*args):
                try:await asyncio.sleep(300)
                finally:self.cancelled=True
        provider=Slow();started=time.monotonic()
        question,origin=await make_question(provider,'equipment','물류창고 화물 운반 작업',[])
        self.assertLess(time.monotonic()-started,6)
        self.assertTrue(provider.cancelled)
        self.assertEqual(origin,'reviewed_question_fallback')
        self.assertIn('장비',question)
        self.assertNotIn('지게차',question)

    async def test_unavailable_model_does_not_leave_an_infinite_question(self):
        class Broken:
            async def json_chat(self,*args):raise ConnectionError('local model unavailable')
        question,origin=await make_question(Broken(),'method','창고에서 지게차 작업',[])
        self.assertTrue(question.endswith('?'))
        self.assertEqual(origin,'reviewed_question_fallback')
