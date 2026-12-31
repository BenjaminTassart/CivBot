import unittest

from env.continents import Continents, W, H, spacing, POINTS
from env.bassin_v2 import BasinV2Env
from env.map_rules import DATA


class ContinentsTest(unittest.TestCase):
    def test_world_and_hydrology(self):
        for seed in range(8):
            w=Continents(seed,seed%2==0)
            self.assertEqual(len(w.tiles),W*H)
            self.assertLessEqual(max(w.sizes),.64*sum(w.sizes))
            self.assertGreaterEqual(len(w.sizes),2)
            self.assertEqual((len(w.rivals),len(w.partners)),(7,12))
            self.assertTrue(w.rivers)
            for path in w.rivers:
                self.assertEqual(len(path),len(set(path)))
                for a,b in zip(path,path[1:]):
                    self.assertTrue(w.tiles[a].river)
                    self.assertIn(b,w.around(a))
                self.assertTrue(w.tiles[path[-1]].river or w.tiles[path[-1]].land in ("mer","lac"))
            starts=[(0,0),*w.rivals,*w.partners]
            for i,p in enumerate(starts):
                self.assertTrue(w.tiles[p].cost)
                for q in starts[:i]:
                    self.assertGreaterEqual(w.dist(p,q),8 if i<8 else 4)
            for t in w.tiles.values():
                if t.resource:
                    k="FEATURE_"+t.feature if t.feature else "TERRAIN_"+t.terrain
                    self.assertIn(t.resource,DATA["placements"][k])

    def test_wrap_and_repeat(self):
        a,b=Continents(111),Continents(111)
        self.assertEqual(a.tiles,b.tiles)
        self.assertEqual(a.metadata(),b.metadata())
        a.tiles[0,0].road=True
        self.assertFalse(b.tiles[0,0].road)
        self.assertNotEqual(b.tiles,Continents(112).tiles)
        for p in list(b.tiles)[::37]:
            for n in b.around(p):
                self.assertIn(p,b.around(n))
                self.assertEqual(b.dist(p,n),1)
        self.assertEqual(spacing(0,W-1),1)
        for i,j in [(0,4513),(123,783),(35,2000)]:
            self.assertEqual(b.dist(POINTS[i],POINTS[j]),spacing(i,j))

    def test_climate(self):
        a=Continents(12,sea=.57,temperature=-1,age=-1)
        b=Continents(12,sea=.66,temperature=1,age=1)
        self.assertGreater(sum(a.sizes),sum(b.sizes))
        self.assertGreater(sum(t.terrain.startswith("SNOW") for t in a.tiles.values()),
                           sum(t.terrain.startswith("SNOW") for t in b.tiles.values()))
        self.assertGreater(sum(t.land=="crete" for t in a.tiles.values()),
                           sum(t.land=="crete" for t in b.tiles.values()))

    def test_training_and_legacy(self):
        e=BasinV2Env()
        e.reset(seed=710)
        w=e.driver.valley
        self.assertIsInstance(w,Continents)
        self.assertTrue(e.driver.fresh_water((0,0)))
        self.assertFalse(w.foreign.intersection(w.paths((0,0))))
        for turn in range(60):
            _,_,end,_,info=e.step(e.driver.legal[0])
            self.assertEqual(info["world_seed"],w.seed)
            self.assertEqual(end,turn==59)
        e=BasinV2Env(profile={"economy":3})
        e.reset(seed=710)
        self.assertEqual(len(e.driver.valley.tiles),469)
