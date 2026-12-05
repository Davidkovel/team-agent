import unittest
from backtest import simulate
def flat(): return {m:(101,110,90,101) if m<530 else (112,112,105,109) for m in range(500,691)}
class Test(unittest.TestCase):
    def test_wait_and_stop_first(self):
        d=flat(); d[530]=(100,150,90,112); d[531]=(112,140,99,112)
        reason,r=simulate(d,'Rompimento')
        self.assertEqual((reason,r[1],r[-1]),('stop_e_alvo_mesma_vela',531,-12))
    def test_retest_required(self):
        d=flat(); d[530]=(108,113,106,112)
        self.assertEqual(simulate(d,'Reteste')[0],'sem_reteste')
    def test_gap(self):
        d=flat(); del d[600]
        self.assertEqual(simulate(d,'Rompimento')[0],'dados_incompletos')
    def test_limit_no_touch(self):
        d=flat(); d[530]=(108,113,106,112); d[531]=(112,130,110,112)
        self.assertEqual(simulate(d,'Rompimento')[0],'fim_sessao')
if __name__=='__main__': unittest.main()
