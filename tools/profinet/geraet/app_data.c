/* Prozessdaten des Profinet-Geraets "ReBeL-Simulation" (Machbarkeitstest).
 *
 * Ersetzt sample_app/app_data.c von p-net v0.2.0 und erfuellt dessen app_data.h.
 *
 *   SPS -> Geraet:  2 Byte, werden gemerkt und in die Statusdatei geschrieben
 *   Geraet -> SPS:  Byte 0 = Spiegel des ersten Bytes von der SPS, Byte 1 = Lebenszaehler (+1 je 500 ms)
 *
 * Der Spiegel zeigt in der SPS sofort, ob beide Richtungen laufen; der Lebenszaehler, ob das Geraet lebt.
 *
 * Copyright 2026 David-Roentgen-Schule Neuwied. Lizenz: GPL, Version 3. */

#include "app_data.h"
#include "app_gsdml.h"
#include "kopplung.h"
#include "osal.h"

#include <string.h>

#define LEBENSTAKT_US 500000

static os_mutex_t * sperre = NULL;
static uint8_t ein[APP_GSDML_EIN_BYTES] = {0};
static uint8_t aus[APP_GSDML_AUS_BYTES] = {0};
static uint32_t aufrufe = 0;
static uint32_t max_abstand_us = 0;
static uint32_t letzter_aufruf_us = 0;
static uint32_t letzter_takt_us = 0;

/* Wird vor dem Start der Threads einmal aus main() ueber kopplung_lesen() angelegt. */
static void sperren (void)
{
   if (sperre == NULL)
   {
      sperre = os_mutex_create();
   }
   os_mutex_lock (sperre);
}

void kopplung_lesen (kopplung_stand_t * stand)
{
   sperren();
   memcpy (stand->ein, ein, sizeof (stand->ein));
   memcpy (stand->aus, aus, sizeof (stand->aus));
   stand->aufrufe = aufrufe;
   stand->max_abstand_us = max_abstand_us;
   max_abstand_us = 0;
   os_mutex_unlock (sperre);
}

uint8_t * app_data_get_input_data (
   uint16_t slot_nbr,
   uint16_t subslot_nbr,
   uint32_t submodule_id,
   bool button_pressed,
   uint16_t * size,
   uint8_t * iops)
{
   uint32_t jetzt = os_get_current_time_us();
   uint32_t abstand;

   (void)slot_nbr;
   (void)subslot_nbr;
   (void)button_pressed;
   if (size == NULL || iops == NULL)
   {
      return NULL;
   }
   if (submodule_id != APP_GSDML_SUBMOD_ID_KOPPLUNG)
   {
      *size = 0;
      *iops = PNET_IOXS_BAD;
      return NULL;
   }

   sperren();
   abstand = jetzt - letzter_aufruf_us;
   /* Pausen ueber 1 s sind Zeiten ohne Verbindung, keine Aussetzer */
   if (aufrufe > 0 && abstand < 1000000 && abstand > max_abstand_us)
   {
      max_abstand_us = abstand;
   }
   letzter_aufruf_us = jetzt;
   aufrufe++;
   if (jetzt - letzter_takt_us >= LEBENSTAKT_US)
   {
      letzter_takt_us = jetzt;
      ein[1]++;
   }
   ein[0] = aus[0];
   os_mutex_unlock (sperre);

   *size = APP_GSDML_EIN_BYTES;
   *iops = PNET_IOXS_GOOD;
   return ein;
}

int app_data_set_output_data (
   uint16_t slot_nbr,
   uint16_t subslot_nbr,
   uint32_t submodule_id,
   uint8_t * data,
   uint16_t size)
{
   (void)slot_nbr;
   (void)subslot_nbr;
   if (
      data == NULL || submodule_id != APP_GSDML_SUBMOD_ID_KOPPLUNG ||
      size != APP_GSDML_AUS_BYTES)
   {
      return -1;
   }
   sperren();
   memcpy (aus, data, size);
   os_mutex_unlock (sperre);
   return 0;
}

/* SPS getrennt, in STOP oder Daten ungueltig: alles auf 0 (so soll es spaeter auch an iRC gehen) */
int app_data_set_default_outputs (void)
{
   sperren();
   memset (aus, 0, sizeof (aus));
   os_mutex_unlock (sperre);
   return 0;
}

/* Das Geraet hat keine Parameter */
int app_data_write_parameter (
   uint16_t slot_nbr,
   uint16_t subslot_nbr,
   uint32_t submodule_id,
   uint32_t index,
   const uint8_t * data,
   uint16_t length)
{
   (void)slot_nbr;
   (void)subslot_nbr;
   (void)submodule_id;
   (void)index;
   (void)data;
   (void)length;
   return -1;
}

int app_data_read_parameter (
   uint16_t slot_nbr,
   uint16_t subslot_nbr,
   uint32_t submodule_id,
   uint32_t index,
   uint8_t ** data,
   uint16_t * length)
{
   (void)slot_nbr;
   (void)subslot_nbr;
   (void)submodule_id;
   (void)index;
   (void)data;
   (void)length;
   return -1;
}
