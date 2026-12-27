/* Prozessdaten des Profinet-Geraets "ReBeL-Simulation" (Machbarkeitstest).
 * Copyright 2026 David-Roentgen-Schule Neuwied. Lizenz: GPL, Version 3 (wird mit p-net v0.2.0 gebunden). */

#ifndef KOPPLUNG_H
#define KOPPLUNG_H

#include <stdint.h>

typedef struct kopplung_stand
{
   uint8_t ein[2];          /* Roboter -> SPS: Byte 0 = Spiegel, Byte 1 = Lebenszaehler */
   uint8_t aus[2];          /* SPS -> Roboter */
   uint32_t aufrufe;        /* wie oft Prozessdaten ausgetauscht wurden */
   uint32_t max_abstand_us; /* groesste Pause zwischen zwei Aufrufen seit der letzten Abfrage */
} kopplung_stand_t;

/* Liest den Stand und setzt max_abstand_us zurueck. */
void kopplung_lesen (kopplung_stand_t * stand);

#endif
