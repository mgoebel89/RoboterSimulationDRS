/* Profinet-Geraet "ReBeL-Simulation": Machbarkeitstest fuer die SPS-Kopplung (Stufe G4).
 *
 * Ersetzt sampleapp_main.c von p-net v0.2.0. Der Stack und die Ablaufsteuerung (sampleapp_common.c, app_utils.c)
 * kommen unveraendert von p-net, die Prozessdaten aus app_data.c.
 *
 *   pn_rebel -i pn0 -s rebel-sim -p /var/lib/.../daten [-j /run/.../status.json]
 *
 * Schreibt einmal je Sekunde den Zustand als JSON in die Statusdatei und jede Aenderung auf die Ausgabe.
 *
 * Copyright 2026 David-Roentgen-Schule Neuwied. Lizenz: GPL, Version 3. */

#include "sampleapp_common.h"
#include "app_gsdml.h"
#include "app_log.h"
#include "app_utils.h"
#include "kopplung.h"
#include "osal.h"
#include "pnal.h"
#include "pnal_filetools.h"
#include <pnet_api.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define ABFRAGE_US       20000 /* Zustand alle 20 ms ansehen */
#define ABFRAGEN_JE_S    50
#define ETH_PRIO         10
#define HINTERGRUND_PRIO 5
#define STAPEL           16384 /* Byte, zusaetzlich zu PTHREAD_STACK_MIN */

/* In sampleapp_common.c vorhanden, fehlt aber in dessen Kopfdatei */
bool app_is_connected_to_controller (app_data_t * app);

/* Von sampleapp_common.c verlangt: keine Taster, die LEDs erscheinen nur als Meldung. */
bool app_get_button (uint16_t id)
{
   (void)id;
   return false;
}

void app_set_led (uint16_t id, bool an)
{
   if (id == APP_PROFINET_SIGNAL_LED_ID && an)
   {
      printf ("BLINKEN: Die SPS sucht dieses Geraet\n");
   }
}

static void hilfe (void)
{
   printf ("Aufruf: pn_rebel -i <Netzwerkkarte> -s <Geraetename> -p <Datenordner> [-j <Statusdatei>] [-q]\n");
}

static void status_schreiben (
   const char * datei,
   const char * karte,
   bool verbunden,
   uint32_t verbindungen,
   uint32_t trennungen,
   const kopplung_stand_t * s)
{
   char vorlaeufig[PNET_MAX_FILE_FULLPATH_SIZE + 8];
   FILE * f;

   snprintf (vorlaeufig, sizeof (vorlaeufig), "%s.neu", datei);
   f = fopen (vorlaeufig, "w");
   if (f == NULL)
   {
      return;
   }
   fprintf (
      f,
      "{\"zeit\": %ld, \"karte\": \"%s\", \"verbunden\": %s, \"verbindungen\": %u, \"trennungen\": %u, "
      "\"von_sps\": [%u, %u], \"zur_sps\": [%u, %u], \"austausche\": %u, \"laengste_pause_ms\": %.1f}\n",
      (long)time (NULL),
      karte,
      verbunden ? "true" : "false",
      verbindungen,
      trennungen,
      s->aus[0],
      s->aus[1],
      s->ein[0],
      s->ein[1],
      s->aufrufe,
      s->max_abstand_us / 1000.0);
   fclose (f);
   rename (vorlaeufig, datei);
}

int main (int argc, char * argv[])
{
   const char * karte = NULL;
   const char * name = APP_GSDML_DEFAULT_STATION_NAME;
   const char * ordner = NULL;
   const char * statusdatei = NULL;
   int wahl;
   int meldestufe = APP_LOG_LEVEL_DEBUG;
   pnet_cfg_t cfg = {0};
   app_utils_netif_namelist_t kartenliste;
   pnet_if_cfg_t if_cfg = {0};
   uint16_t anschluesse = 1;
   app_data_t * app;
   kopplung_stand_t stand;
   uint8_t alt[2] = {0, 0};
   bool verbunden = false;
   uint32_t verbindungen = 0;
   uint32_t trennungen = 0;
   uint32_t runde = 0;
   uint32_t pause_us = 0;

   setvbuf (stdout, NULL, _IOLBF, 0);

   while ((wahl = getopt (argc, argv, "i:s:p:j:qh")) != -1)
   {
      switch (wahl)
      {
      case 'i':
         karte = optarg;
         break;
      case 's':
         name = optarg;
         break;
      case 'p':
         ordner = optarg;
         break;
      case 'j':
         statusdatei = optarg;
         break;
      case 'q':
         meldestufe = APP_LOG_LEVEL_WARNING;
         break;
      default:
         hilfe();
         return EXIT_FAILURE;
      }
   }
   if (karte == NULL || ordner == NULL)
   {
      hilfe();
      return EXIT_FAILURE;
   }
   if (strcmp (karte, "eth0") == 0)
   {
      /* Die SPS vergibt die IP-Adresse der Karte; auf eth0 waere der Container danach nicht mehr erreichbar. */
      printf ("FEHLER: eth0 nicht erlaubt, das Geraet braucht eine eigene Netzwerkkarte.\n");
      return EXIT_FAILURE;
   }
   if (strlen (name) >= sizeof (cfg.station_name) || strlen (ordner) >= sizeof (cfg.file_directory))
   {
      printf ("FEHLER: Geraetename oder Ordner zu lang.\n");
      return EXIT_FAILURE;
   }

   app_log_set_log_level (meldestufe);
   kopplung_lesen (&stand); /* legt die Sperre an, bevor es weitere Threads gibt */

   app_pnet_cfg_init_default (&cfg);
   strcpy (cfg.station_name, name);
   strcpy (cfg.file_directory, ordner);
   if (app_utils_pnet_cfg_init_netifs (karte, &kartenliste, &anschluesse, &if_cfg) != 0)
   {
      printf ("FEHLER: Netzwerkkarte %s nicht nutzbar.\n", karte);
      return EXIT_FAILURE;
   }
   cfg.if_cfg = if_cfg;
   cfg.num_physical_ports = anschluesse;
   cfg.pnal_cfg.eth_recv_thread.prio = ETH_PRIO;
   cfg.pnal_cfg.eth_recv_thread.stack_size = STAPEL;
   cfg.pnal_cfg.bg_worker_thread.prio = HINTERGRUND_PRIO;
   cfg.pnal_cfg.bg_worker_thread.stack_size = STAPEL;

   app = app_init (&cfg);
   if (app == NULL || app_start (app, RUN_IN_SEPARATE_THREAD) != 0)
   {
      printf ("FEHLER: Profinet-Stack startet nicht (root-Rechte? Ports 34964/49152 frei?).\n");
      return EXIT_FAILURE;
   }
   printf ("BEREIT: Karte %s, Vorgabename \"%s\" (ein von der SPS vergebener Name gilt weiter)\n", karte, name);

   for (;;)
   {
      bool jetzt = app_is_connected_to_controller (app);

      kopplung_lesen (&stand);
      if (jetzt && !verbunden)
      {
         verbindungen++;
         printf ("VERBUNDEN mit der SPS (Nr. %u)\n", verbindungen);
      }
      if (!jetzt && verbunden)
      {
         trennungen++;
         printf ("GETRENNT von der SPS (Trennung Nr. %u, Grund siehe Zeilen darueber)\n", trennungen);
      }
      verbunden = jetzt;
      if (memcmp (alt, stand.aus, sizeof (alt)) != 0)
      {
         printf ("DATEN von der SPS: %3u %3u  (0x%02X 0x%02X)\n", stand.aus[0], stand.aus[1], stand.aus[0], stand.aus[1]);
         memcpy (alt, stand.aus, sizeof (alt));
      }
      if (stand.max_abstand_us > pause_us)
      {
         pause_us = stand.max_abstand_us;
      }
      if (statusdatei != NULL && runde % ABFRAGEN_JE_S == 0)
      {
         stand.max_abstand_us = pause_us;
         status_schreiben (statusdatei, karte, verbunden, verbindungen, trennungen, &stand);
         pause_us = 0;
      }
      runde++;
      os_usleep (ABFRAGE_US);
   }
}
