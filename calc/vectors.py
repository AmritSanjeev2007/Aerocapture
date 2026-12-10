""" Operations on 3D vectors (NumPy arrays of 3 doubles), compiled with Numba so the compiled calculations can use
them. Written out component by component, which Numba turns into a few instructions with no temporary arrays. """

import math

import numpy as np
from numba import njit
from numpy.typing import NDArray


@njit(cache=True)
def dot(left: NDArray[np.float64], right: NDArray[np.float64]) -> float:
    """ The dot product of two 3D vectors. """
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


@njit(cache=True)
def magnitude(vector: NDArray[np.float64]) -> float:
    """ The magnitude (length) of a 3D vector. """
    return math.sqrt(dot(vector, vector))


@njit(cache=True)
def cross(left: NDArray[np.float64], right: NDArray[np.float64]) -> NDArray[np.float64]:
    """ The cross product of two 3D vectors. """
    return np.array([
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    ])
