"""Synthetic regression tests for the integrated motion module."""
import math
import unittest
from contf.stickman_motion import two_bone_ik as ik

class IKRegression(unittest.TestCase):
    def check_pose(self, o, t, u, l):
        e, w = ik(o, t, u, l)
        self.assertTrue(math.isclose(math.dist(o,e),u,rel_tol=1e-6))
        self.assertTrue(math.isclose(math.dist(e,w),l,rel_tol=1e-6))
    def test_normal(self):
        for t in [(1,.5),(100,0),(0,0)]: self.check_pose((0,0),t,1,1)
    def test_tiny(self): self.check_pose((0,0),(1e-12,0),1e-12,1e-12)
    def test_large(self): self.check_pose((0,0),(1e200,0),1e200,1e200)
    def test_nan(self):
        with self.assertRaises(ValueError): ik((0,0),(math.nan,0),1,1)
    def test_inf(self):
        with self.assertRaises(ValueError): ik((0,0),(1,0),math.inf,1)
    def test_overflow(self):
        with self.assertRaises(ValueError): ik((-1e308,0),(1e308,0),1,1)
    def test_invalid_points(self):
        for bad in [(), (0,), (0,0,0), None, 1, '12', {0:0,1:0}]:
            for o,t in [(bad,(1,0)),((0,0),bad)]:
                with self.subTest(origin=o,target=t):
                    with self.assertRaises(ValueError): ik(o,t,1,1)
    def test_valid_list_and_tuple(self):
        self.assertEqual(ik([0,0],[1,0],1,1),ik((0,0),(1,0),1,1))
