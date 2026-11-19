"""Pure arithmetic for the registered family; second audit does not import it."""
import math

def holm_adjust(p_values):
    values=tuple(p_values)
    if any(not math.isfinite(p) or p<0 or p>1 for p in values):
        raise ValueError('Finite probabilities required')
    result=[0.]*len(values);previous=0.
    for rank,index in enumerate(sorted(range(len(values)),key=lambda i:values[i])):
        previous=max(previous,min(1.,(len(values)-rank)*values[index]))
        result[index]=previous
    return result
