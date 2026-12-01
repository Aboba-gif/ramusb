// Firefox supports file: URLs for SOCKS Unix sockets (Mozilla bug 1211567).
user_pref("network.proxy.type", 1);
user_pref("network.proxy.socks", "file:///run/ramusb-tor/socks");
user_pref("network.proxy.socks_version", 5);
user_pref("network.proxy.socks_remote_dns", true);
user_pref("network.proxy.socks5_remote_dns", true);
user_pref("network.proxy.no_proxies_on", "");
user_pref("network.proxy.allow_hijacking_localhost", true);
user_pref("network.proxy.failover_direct", false);
user_pref("network.trr.mode", 5);
user_pref("network.dns.blockDotOnion", false);
user_pref("media.peerconnection.enabled", false);
