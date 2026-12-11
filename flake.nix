{
  description = "Nebula Commander for Linux - GTK4/libadwaita desktop app";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-25.11";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
      in
      {
        packages = rec {
          nebula-commander-desktop = pkgs.callPackage ./nix/client-desktop-package.nix { };
          default = nebula-commander-desktop;
        };

        devShells.default = pkgs.mkShell {
          packages = with pkgs; [
            (python313.withPackages (ps: [ ps.pygobject3 ps.jeepney ]))
            gtk4
            libadwaita
            gobject-introspection
          ];
          shellHook = ''
            echo "Nebula Commander Linux app dev shell. Run: python -m nebula_commander_app.desktop"
          '';
        };

        # `nix flake check` evaluates the NixOS module as part of a real system.
        # The service side (D-Bus policy, polkit rule) comes from the
        # nebula-commander-service flake; this module only adds the app.
        checks.nixos-module-eval =
          (nixpkgs.lib.nixosSystem {
            inherit system;
            modules = [
              ./nix/client-desktop-module.nix
              ({ ... }: {
                boot.isContainer = true;
                system.stateVersion = "25.11";
                services.ncclient-desktop.enable = true;
              })
            ];
          }).config.system.build.toplevel;
      }
    )
    // {
      nixosModules.default = import ./nix/client-desktop-module.nix;
    };
}
