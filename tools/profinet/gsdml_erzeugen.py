"""Erzeugt die Geraetebeschreibung (GSDML) des Profinet-Geraets "ReBeL-Simulation" fuer PLCnext Engineer.

  python3 tools/profinet/gsdml_erzeugen.py

Kennungen und Laengen muessen zu geraet/app_gsdml.h passen (prueft tests/test_profinet.py). Aufbau nach der
GSDML der p-net-Beispielanwendung (V2.4). VendorID 0x0493/DeviceID 0x0002 sind die der p-net-Beispielanwendung:
nur fuer Versuche im eigenen Netz, eine eigene Herstellerkennung vergibt PROFIBUS & PROFINET International.
"""

import os

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = "GSDML-V2.4-DRS-ReBeL-Simulation-20261227.xml"
EIN_BYTES = AUS_BYTES = 2


def bits(richtung, byte):
    kuerzel, text = ("E", "Roboter an SPS") if richtung == "Input" else ("A", "SPS an Roboter")
    felder, texte = [], [("T_%s%d" % (kuerzel, byte), "%s Byte %d" % (text, byte))]
    for bit in range(8):
        kennung = "T_%s%d_%d" % (kuerzel, byte, bit)
        felder.append('                              <BitDataItem BitOffset="%d" TextId="%s"/>' % (bit, kennung))
        texte.append((kennung, "%s Bit %d.%d" % (text, byte, bit)))
    xml = ('                           <DataItem DataType="Unsigned8" UseAsBits="true" TextId="T_%s%d">\n%s\n'
           '                           </DataItem>' % (kuerzel, byte, "\n".join(felder)))
    return xml, texte


def gsdml():
    texte = [("T_INFO", "ReBeL-Simulation der DRS Neuwied (Versuchsgeraet, Profinet-Stack p-net)"),
             ("T_DAP", "ReBeL-Simulation"), ("T_X1", "X1"), ("T_P1", "X1 P1"),
             ("T_MODUL", "Kopplung 2 Byte"),
             ("T_MODUL_INFO", "2 Byte vom Roboter zur SPS, 2 Byte von der SPS zum Roboter")]
    teile = {}
    for richtung, anzahl in (("Input", EIN_BYTES), ("Output", AUS_BYTES)):
        stuecke = [bits(richtung, b) for b in range(anzahl)]
        teile[richtung] = "\n".join(x for x, _ in stuecke)
        for _, t in stuecke:
            texte += t
    return VORLAGE % {"ein": teile["Input"], "aus": teile["Output"], "texte": "\n".join(
        '               <Text TextId="%s" Value="%s"/>' % t for t in texte)}


VORLAGE = """<?xml version="1.0" encoding="iso-8859-1"?>
<ISO15745Profile xmlns="http://www.profibus.com/GSDML/2003/11/DeviceProfile" \
xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" \
xsi:schemaLocation="http://www.profibus.com/GSDML/2003/11/DeviceProfile ..\\xsd\\GSDML-DeviceProfile-V2.4.xsd">
   <ProfileHeader>
      <ProfileIdentification>PROFINET Device Profile</ProfileIdentification>
      <ProfileRevision>1.00</ProfileRevision>
      <ProfileName>Device Profile for PROFINET Devices</ProfileName>
      <ProfileSource>PROFIBUS Nutzerorganisation e. V. (PNO)</ProfileSource>
      <ProfileClassID>Device</ProfileClassID>
      <ISO15745Reference>
         <ISO15745Part>4</ISO15745Part>
         <ISO15745Edition>1</ISO15745Edition>
         <ProfileTechnology>GSDML</ProfileTechnology>
      </ISO15745Reference>
   </ProfileHeader>
   <ProfileBody>
      <DeviceIdentity VendorID="0x0493" DeviceID="0x0002">
         <InfoText TextId="T_INFO"/>
         <VendorName Value="DRS Neuwied (Versuch, p-net)"/>
      </DeviceIdentity>
      <DeviceFunction>
         <Family MainFamily="I/O" ProductFamily="ReBeL-Simulation"/>
      </DeviceFunction>
      <ApplicationProcess>
         <DeviceAccessPointList>
            <DeviceAccessPointItem ID="DAP_1" PNIO_Version="V2.4" PhysicalSlots="0..1" ModuleIdentNumber="0x00000001" \
MinDeviceInterval="256" DNS_CompatibleName="rebel-sim" FixedInSlots="0" ObjectUUID_LocalIndex="1" \
DeviceAccessSupported="false" MultipleWriteSupported="true" CheckDeviceID_Allowed="true" \
NameOfStationNotTransferable="false" LLDP_NoD_Supported="true" ResetToFactoryModes="1..2">
               <ModuleInfo>
                  <Name TextId="T_DAP"/>
                  <InfoText TextId="T_INFO"/>
                  <VendorName Value="DRS Neuwied (Versuch, p-net)"/>
                  <OrderNumber Value="DRS-REBEL-SIM"/>
                  <HardwareRelease Value="1.0"/>
                  <SoftwareRelease Value="V0.2.0"/>
               </ModuleInfo>
               <CertificationInfo ConformanceClass="B" ApplicationClass="" NetloadClass="I"/>
               <IOConfigData MaxInputLength="244" MaxOutputLength="244"/>
               <UseableModules>
                  <ModuleItemRef ModuleItemTarget="MOD_50" FixedInSlots="1"/>
               </UseableModules>
               <VirtualSubmoduleList>
                  <VirtualSubmoduleItem ID="SUB_DAP" SubmoduleIdentNumber="0x00000001" Writeable_IM_Records="1 2 3" \
MayIssueProcessAlarm="false">
                     <IOData/>
                     <ModuleInfo>
                        <Name TextId="T_DAP"/>
                        <InfoText TextId="T_INFO"/>
                     </ModuleInfo>
                  </VirtualSubmoduleItem>
               </VirtualSubmoduleList>
               <SystemDefinedSubmoduleList>
                  <InterfaceSubmoduleItem ID="SUB_X1" SubmoduleIdentNumber="0x00008000" SubslotNumber="32768" \
TextId="T_X1" SupportedRT_Classes="RT_CLASS_1" SupportedProtocols="SNMP;LLDP" \
NetworkComponentDiagnosisSupported="false" PTP_BoundarySupported="true" DCP_BoundarySupported="true">
                     <ApplicationRelations StartupMode="Advanced">
                        <TimingProperties SendClock="32" ReductionRatio="8 16 32 64 128 256 512"/>
                     </ApplicationRelations>
                  </InterfaceSubmoduleItem>
                  <PortSubmoduleItem ID="SUB_P1" SubmoduleIdentNumber="0x00008001" SubslotNumber="32769" \
TextId="T_P1" MaxPortRxDelay="350" MaxPortTxDelay="160">
                     <MAUTypeList>
                        <MAUTypeItem Value="30"/>
                        <MAUTypeItem Value="16"/>
                        <MAUTypeItem Value="5"/>
                     </MAUTypeList>
                  </PortSubmoduleItem>
               </SystemDefinedSubmoduleList>
            </DeviceAccessPointItem>
         </DeviceAccessPointList>
         <ModuleList>
            <ModuleItem ID="MOD_50" ModuleIdentNumber="0x00000050">
               <ModuleInfo>
                  <Name TextId="T_MODUL"/>
                  <InfoText TextId="T_MODUL_INFO"/>
                  <HardwareRelease Value="1.0"/>
                  <SoftwareRelease Value="1.0"/>
               </ModuleInfo>
               <VirtualSubmoduleList>
                  <VirtualSubmoduleItem ID="SUB_150" SubmoduleIdentNumber="0x00000150" MayIssueProcessAlarm="false">
                     <IOData>
                        <Input Consistency="All items consistency">
%(ein)s
                        </Input>
                        <Output Consistency="All items consistency">
%(aus)s
                        </Output>
                     </IOData>
                     <ModuleInfo>
                        <Name TextId="T_MODUL"/>
                        <InfoText TextId="T_MODUL_INFO"/>
                     </ModuleInfo>
                  </VirtualSubmoduleItem>
               </VirtualSubmoduleList>
            </ModuleItem>
         </ModuleList>
         <ExternalTextList>
            <PrimaryLanguage>
%(texte)s
            </PrimaryLanguage>
         </ExternalTextList>
      </ApplicationProcess>
   </ProfileBody>
</ISO15745Profile>
"""


if __name__ == "__main__":
    ziel = os.path.join(HIER, DATEI)
    with open(ziel, "w", encoding="iso-8859-1", newline="\r\n") as f:
        f.write(gsdml())
    print("geschrieben:", ziel)
