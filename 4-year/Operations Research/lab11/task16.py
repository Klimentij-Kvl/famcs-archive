#!/usr/bin/env python3
"""Exhaustive solver for cryptarithm task 16.

Assumption confirmed for the task: letters A..J must take the numbers
1..10 bijectively (each number is used exactly once).
"""

from itertools import permutations

LETTERS = "ABCDEFGHIJ"
NUMBERS = set(range(1, 11))


def find_solutions():
    """Return all solutions, enumerating every ordered bottom row G,H,I,J."""
    checked = 0
    unique_lower_seven = 0
    positive_top = 0
    solutions = []

    # The bottom row consists of four distinct numbers, in order.
    for G, H, I, J in permutations(range(1, 11), 4):
        checked += 1

        # Third row: every letter is the absolute difference of the two below.
        D = abs(G - H)
        E = abs(H - I)
        F = abs(I - J)

        # A difference must be positive, and all seven values must differ.
        if min(D, E, F) < 1:
            continue
        lower_seven = [D, E, F, G, H, I, J]
        if len(set(lower_seven)) != 7:
            continue
        unique_lower_seven += 1

        # Second row, then the top vertex.
        B = abs(D - E)
        C = abs(E - F)
        A = abs(B - C)
        if min(A, B, C) < 1:
            continue
        positive_top += 1

        values = {
            "A": A, "B": B, "C": C,
            "D": D, "E": E, "F": F,
            "G": G, "H": H, "I": I, "J": J,
        }

        # The ten letters must use 1..10 exactly once.
        if set(values.values()) == NUMBERS and len(set(values.values())) == 10:
            solutions.append(values)

    # Stable output order for repeatable results.
    solutions.sort(key=lambda item: tuple(item[letter] for letter in LETTERS))
    stats = {
        "checked_bottom_rows": checked,
        "unique_lower_seven": unique_lower_seven,
        "positive_all_rows": positive_top,
        "solutions": len(solutions),
    }
    return solutions, stats


def verify(solution):
    """Raise AssertionError if any condition is violated."""
    assert set(solution) == set(LETTERS)
    assert set(solution.values()) == NUMBERS
    assert solution["A"] == abs(solution["B"] - solution["C"])
    assert solution["B"] == abs(solution["D"] - solution["E"])
    assert solution["C"] == abs(solution["E"] - solution["F"])
    assert solution["D"] == abs(solution["G"] - solution["H"])
    assert solution["E"] == abs(solution["H"] - solution["I"])
    assert solution["F"] == abs(solution["I"] - solution["J"])


def main():
    solutions, stats = find_solutions()

    print("Перебор завершен.")
    print(f"Проверено перестановок нижнего ряда: {stats['checked_bottom_rows']}")
    print(f"После проверки уникальности D..J: {stats['unique_lower_seven']}")
    print(f"После проверки положительности A..C: {stats['positive_all_rows']}")
    print(f"Количество полных решений: {stats['solutions']}\n")

    for number, solution in enumerate(solutions, start=1):
        verify(solution)
        values = "  ".join(f"{letter}={solution[letter]}" for letter in LETTERS)
        print(f"Решение {number}: {values}")

    if not solutions:
        raise SystemExit("Допустимых решений не найдено.")

    print("\nПроверка всех найденных решений пройдена.")


if __name__ == "__main__":
    main()
