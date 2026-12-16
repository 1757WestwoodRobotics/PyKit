from typing import Callable

from rev import REVLibError, SparkBase


def tryUntilOk(attemps: int, command: Callable[[], REVLibError]):
    for _ in range(attemps):
        error = command()
        if error == REVLibError.OK:
            break


def isOk(
    spark: SparkBase, supplier: Callable[[], float], consumer: Callable[[float], None]
):
    value = supplier()
    if spark.get_last_error() == REVLibError.OK:
        consumer(value)


def isOkMulti(
    spark: SparkBase,
    suppliers: list[Callable[[], float]],
    consumer: Callable[[list[float]], None],
):
    values: list[float] = []
    for supplier in suppliers:
        values.append(supplier())
        if spark.get_last_error() is not REVLibError.OK:
            return

    consumer(values)
