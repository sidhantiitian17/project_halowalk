# OpenWrt package for Halo Gateway (HALO: Household Adaptive Link Orchestration).
# Built by openwrt/build.sh, which stages the Python payload into src/ first. Architecture independent (PKGARCH:=all).
include $(TOPDIR)/rules.mk

PKG_NAME:=halo-gateway
PKG_VERSION:=$(shell cat $(CURDIR)/src/VERSION)
PKG_RELEASE:=1
PKG_LICENSE:=LicenseRef-Halo
PKG_LICENSE_FILES:=LICENSE.md
PKG_MAINTAINER:=Halo Gateway project

include $(INCLUDE_DIR)/package.mk

define Package/halo-gateway
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Halo Gateway adaptive QoS for the mixed home network
  URL:=https://github.com/sidhantiitian17/project_halowalk
  PKGARCH:=all
  DEPENDS:=+python3-light +python3-ctypes +python3-email +python3-urllib +python3-uuid +python3-codecs \
	+kmod-sched-cake +kmod-sched-core +kmod-dummy +kmod-nf-conntrack-netlink +kmod-nfnetlink-log \
	+tc-full +ip-full +nftables-json +rpcd +uhttpd-mod-ubus
endef

define Package/halo-gateway/description
  Classifies home traffic (calls, games, streaming, downloads) and shapes it with CAKE so interactive
  traffic stays smooth. Dashboard on port 8080 (http://halo.lan:8080), sign-in with the router password,
  and a Halo Gateway page under LuCI > Services. Nothing changes the network until it is turned on.
endef

define Package/halo-gateway/conffiles
/etc/config/halo
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/. $(PKG_BUILD_DIR)/
endef

define Build/Compile
endef

define Package/halo-gateway/install
	$(CP) ./files/. $(1)/
	$(INSTALL_DIR) $(1)/usr/lib/halo
	$(CP) $(PKG_BUILD_DIR)/payload/. $(1)/usr/lib/halo/
endef

define Package/halo-gateway/postinst
#!/bin/sh
[ -n "$$IPKG_INSTROOT" ] && exit 0
rm -f /tmp/luci-indexcache* /tmp/luci-modulecache/* 2>/dev/null
/etc/init.d/rpcd reload 2>/dev/null
/etc/init.d/halo enable
/etc/init.d/halo restart
logger -t halo "installed: open http://halo.lan:8080 or LuCI > Services > Halo Gateway to set it up"
exit 0
endef

define Package/halo-gateway/prerm
#!/bin/sh
[ -n "$$IPKG_INSTROOT" ] && exit 0
/etc/init.d/halo stop
/etc/init.d/halo disable
PYTHONPATH=/usr/lib/halo python3 -c 'from halo.router import netstate; netstate.restore()' 2>/dev/null
uci -q delete dhcp.halo_lan && uci commit dhcp && /etc/init.d/dnsmasq reload
exit 0
endef

define Package/halo-gateway/postrm
#!/bin/sh
[ -n "$$IPKG_INSTROOT" ] && exit 0
[ -f /etc/halo/snapshot.json ] || rm -rf /etc/halo
rm -rf /usr/lib/halo
rm -rf /var/run/halo
rm -f /tmp/luci-indexcache* 2>/dev/null
exit 0
endef

$(eval $(call BuildPackage,halo-gateway))
