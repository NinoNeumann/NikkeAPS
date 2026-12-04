import unittest
from nikkeaps.extraction.roster_plan import segments


class RosterPlanTests(unittest.TestCase):
    def plan(self,*names):
        return [{'role':name,'card':[i,0]} for i,name in enumerate(names)]

    def test_unknown_card_splits_arrow_sequence(self):
        result=segments(self.plan('a',None,'b','c'),{'a','b','c'})
        self.assertEqual([[p['role'] for p in g] for g in result],[['a'],['b','c']])

    def test_duplicate_identity_is_never_visited(self):
        result=segments(self.plan('a','b','a','c'),{'a','b','c'})
        self.assertEqual([[p['role'] for p in g] for g in result],[['b'],['c']])

    def test_unrequested_character_splits_arrow_sequence(self):
        result=segments(self.plan('a','other','b'),{'a','b'})
        self.assertEqual([len(g) for g in result],[1,1])

    def test_visible_order_and_coordinates_are_preserved(self):
        plan=self.plan('c','b','a')
        result=segments(plan,{'a','b','c'})
        self.assertEqual(result,[plan])


if __name__=='__main__':unittest.main()
