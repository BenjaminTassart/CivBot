import unittest

from env import map_rules as rules
from env.bassin_v2 import BasinV2Env, Borough
from env.valley import Tile, neighbors


class MapRulesTest(unittest.TestCase):
    def test_housing_and_opening(self):
        self.assertEqual(rules.DATA["housing"]["FARM"],.5)
        self.assertEqual(rules.DATA["housing"]["MINE"],0)
        e=BasinV2Env()
        e.reset(seed=8)
        b=e.driver
        t=b.towns[0]
        self.assertIn(6,b.legal)
        b.assign(t,6)
        self.assertEqual(t.cost,15)
        t.work=t.cost
        b.finish(t)
        self.assertNotIn(6,b.options(t))
        self.assertNotIn(6,t.built)

    def test_plot_layers(self):
        self.assertEqual(rules.plot(Tile("plaine")),(1,1,0))
        self.assertEqual(rules.plot(Tile("bois")),(1,2,0))
        self.assertEqual(rules.plot(Tile("colline",improvement="atelier"),known={"TECH_APPRENTICESHIP"}),(1,4,0))
        self.assertEqual(rules.plot(Tile("rive","fete","verger")),(2,0,5))
        self.assertEqual(rules.plot(Tile("rive","RICE",feature="MARSH")),(4,0,0))
        self.assertEqual(rules.plot(Tile("rive","RICE","verger",feature="MARSH")),(4,0,0))
        self.assertEqual(rules.plot(Tile("plaine",district=14)),(0,0,0))

    def test_building_interactions(self):
        for grain in ("WHEAT","RICE","MAIZE"):
            tile=Tile("plaine",grain)
            self.assertEqual(rules.plot(tile,{3})[0],rules.plot(tile)[0]+1)
        self.assertEqual(rules.plot(Tile("plaine"),{3}),(1,1,0))
        self.assertEqual(rules.plot(Tile("lac"),{19}),(2,0,1))
        self.assertEqual(rules.capacity({19,9}),1)
        self.assertEqual(rules.capacity({19}),1)
        self.assertFalse(rules.available(3,set(),{"TECH_THE_WHEEL"},False))
        self.assertTrue(rules.available(3,set(),{"TECH_THE_WHEEL"},True))
        self.assertFalse(rules.available(21,{14},{"TECH_EDUCATION"},True))
        self.assertTrue(rules.available(21,{4,14},{"TECH_EDUCATION"},True))
        t=Borough(1,0,0)
        base=rules.city(t,False)
        t.built.update({14,4,21})
        new=rules.city(t,False)
        self.assertEqual(new[3]-base[3],6)
        self.assertEqual(new[4]-base[4],-4)

    def test_district_progress_and_discount(self):
        known={"TECH_WRITING","TECH_CURRENCY"}
        self.assertEqual(rules.district_cost(14,set(),[]),27)
        full=rules.district_cost(14,known,[])
        self.assertEqual(full,31)
        cities=[Borough(1,0,0,districts={15:(1,0)}) for _ in range(2)]
        self.assertEqual(rules.district_cost(14,known,cities),18)
        cities[0].job=14
        self.assertEqual(rules.district_cost(14,known,cities),full)

    def test_lock_price_and_adjacency(self):
        e=BasinV2Env(profile={"economy":4,"costs":{"DISTRICT_CAMPUS":99}})
        e.reset(seed=7)
        b=e.driver
        t=b.towns[0]
        b.known.add("TECH_WRITING")
        b.assign(t,14)
        price=t.cost
        self.assertEqual(price,rules.district_cost(14,b.known,[]))
        b.known.add("CIVIC_CODE_OF_LAWS")
        b.prepare()
        self.assertEqual(t.cost,price)
        v=b.valley
        q=(4,0)
        for n in neighbors(q):
            v.tiles[n]=Tile("plaine")
        a,c,d,*_=neighbors(q)
        v.tiles[a]=Tile("crete")
        v.tiles[c].district=18
        v.tiles[d].district=17
        v.tiles[q]=Tile("rive")
        self.assertEqual(v.adjacency(q,14),2)
        self.assertEqual(v.adjacency(q,15),5)
