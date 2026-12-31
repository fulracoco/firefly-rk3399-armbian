import dbus, dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

DBusGMainLoop(set_as_default=True)
bus=dbus.SystemBus()
iface='org.bluez.Agent1'
adapter='org.bluez.Adapter1'
def props(path):
    return dbus.Interface(bus.get_object('org.bluez',path),'org.freedesktop.DBus.Properties')

radio=props('/org/bluez/hci0')
class Reject(dbus.DBusException):
    _dbus_error_name='org.bluez.Error.Rejected'

def check():
    if not (radio.Get(adapter,'Pairable') and radio.Get(adapter,'Discoverable')):
        raise Reject('Pairing closed')

class Agent(dbus.service.Object):
    @dbus.service.method(iface,in_signature='o',out_signature='')
    def RequestAuthorization(self,device):
        check()

    @dbus.service.method(iface,in_signature='ou',out_signature='')
    def RequestConfirmation(self,device,passkey):
        check()

    @dbus.service.method(iface,in_signature='os',out_signature='')
    def AuthorizeService(self,device,uuid):
        if uuid.lower() not in ['0000'+u+'-0000-1000-8000-00805f9b34fb' for u in ('110a','110b','110c','110d','110e','110f')]:
            raise Reject('Audio only')
        if not props(device).Get('org.bluez.Device1','Paired'):
            check()

    @dbus.service.method(iface,in_signature='',out_signature='')
    def Cancel(self):
        pass

    @dbus.service.method(iface,in_signature='',out_signature='')
    def Release(self):
        loop.quit()

def changed(interface,values,invalidated):
    if interface=='org.bluez.Device1' and values.get('Paired'):
        radio.Set(adapter,'Discoverable',dbus.Boolean(False))
        radio.Set(adapter,'Pairable',dbus.Boolean(False))

loop=GLib.MainLoop()
path='/firefly/audio'
agent=Agent(bus,path)
manager=dbus.Interface(bus.get_object('org.bluez','/org/bluez'),'org.bluez.AgentManager1')
manager.RegisterAgent(path,'NoInputNoOutput')
manager.RequestDefaultAgent(path)
for key,value in [('Powered',dbus.Boolean(True)),('Alias','Firefly Audio'),('Discoverable',dbus.Boolean(False)),('Pairable',dbus.Boolean(False)),('PairableTimeout',dbus.UInt32(120)),('DiscoverableTimeout',dbus.UInt32(120))]:
    radio.Set(adapter,key,value)
bus.add_signal_receiver(changed,signal_name='PropertiesChanged',dbus_interface='org.freedesktop.DBus.Properties',bus_name='org.bluez')
loop.run()
