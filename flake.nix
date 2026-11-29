{
  description = "Vogon native development environment";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      eachSystem = nixpkgs.lib.genAttrs systems;
      environment = system:
        let
          pkgs = import nixpkgs { inherit system; };
          postgres = pkgs.postgresql_16.withPackages (p: [ p.pgvector ]);
          # Official prebuilt Ollama binaries (no source compilation). Each URL+hash
          # pins the exact artifact; Linux tarballs bundle CUDA runtime libraries.
          ollamaSrcs = {
            x86_64-linux = {
              url = "https://github.com/ollama/ollama/releases/download/v0.40.13/ollama-linux-amd64.tar.zst";
              hash = "sha256-yUkOD1IL4hJx2WnmcD8BImix05+LcN1YhU5b/venW7Y=";
            };
            aarch64-linux = {
              url = "https://github.com/ollama/ollama/releases/download/v0.40.13/ollama-linux-arm64.tar.zst";
              hash = "sha256-kT2aKNptqG1VHOTKUxRXdnuxTVEcvB1cqT6bO4uahmY=";
            };
            x86_64-darwin = {
              url = "https://github.com/ollama/ollama/releases/download/v0.40.13/ollama-darwin.tgz";
              hash = "sha256-uuKSUiMrnhNYz1gBp9ZaB0Qq8Y+1Rny2jH/DcR9ZxRE=";
            };
            aarch64-darwin = {
              url = "https://github.com/ollama/ollama/releases/download/v0.40.13/ollama-darwin.tgz";
              hash = "sha256-uuKSUiMrnhNYz1gBp9ZaB0Qq8Y+1Rny2jH/DcR9ZxRE=";
            };
          };
          ollama = pkgs.stdenvNoCC.mkDerivation {
            pname = "ollama";
            version = "0.40.13";
            src = pkgs.fetchurl {
              url = ollamaSrcs.${system}.url;
              hash = ollamaSrcs.${system}.hash;
            };
            dontUnpack = true;
            nativeBuildInputs = [ pkgs.zstd ];
            buildPhase = ''
              mkdir -p unpacked && cd unpacked
              case "$src" in
                *.tar.zst) zstd -dc "$src" | tar -xf - ;;
                *.tgz) tar -xzf "$src" ;;
              esac
            '';
            installPhase =
              if pkgs.stdenv.isDarwin then ''
                # macOS release is a flat bundle.
                mkdir -p "$out/bin" "$out/lib/ollama"
                cp ollama "$out/bin/ollama"
                chmod +x "$out/bin/ollama"
                cp -n *.so "$out/lib/ollama/" 2>/dev/null || true
                cp -n llama-server llama-quantize "$out/lib/ollama/" 2>/dev/null || true
                test -x "$out/bin/ollama"
              '' else ''
                mkdir -p "$out"
                cp -r bin "$out/bin"
                cp -r lib "$out/lib"
                chmod +x "$out/bin/ollama"
                test -x "$out/bin/ollama"
              '';
            meta.mainProgram = "ollama";
          };
          helpers = pkgs.symlinkJoin {
            name = "vogon-dev-helpers";
            paths = map (name: pkgs.writeShellApplication {
              inherit name;
              runtimeInputs = [ pkgs.uv pkgs.python311 postgres pkgs.temporal-cli pkgs.coreutils pkgs.curl ollama ];
              text = builtins.readFile (./nix + "/${name}.sh");
            }) [ "vogon-dev-sync" "vogon-postgres" "vogon-temporal" "vogon-services" "vogon-django" "vogon-ollama" ];
          };
        in { inherit pkgs postgres ollama helpers; };
    in {
      packages = eachSystem (system: { default = (environment system).helpers; });
      checks = eachSystem (system:
        let inherit (environment system) pkgs helpers;
        in {
          inherit helpers;
          syntax = pkgs.runCommand "vogon-dev-script-syntax" { nativeBuildInputs = [ pkgs.shellcheck ]; } ''
            for script in ${./nix}/*.sh; do
              bash -n "$script"
              shellcheck --shell=bash "$script"
            done
            touch "$out"
          '';
        });
      devShells = eachSystem (system:
        let inherit (environment system) pkgs postgres ollama helpers;
        in { default = pkgs.mkShell {
          packages = [ pkgs.python311 pkgs.uv pkgs.gnumake pkgs.stdenv.cc pkgs.pkg-config
            pkgs.libffi pkgs.openssl postgres pkgs.temporal-cli pkgs.zsh ollama helpers ];
          UV_PYTHON = "${pkgs.python311}/bin/python3.11";
          UV_PYTHON_DOWNLOADS = "never";
          UV_NO_MANAGED_PYTHON = "1";
          UV_LOCKED = "1";
          UV_NO_BUILD_ISOLATION_PACKAGE = "vogon";
          UV_PROJECT_ENVIRONMENT = ".venv";
          LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc.lib pkgs.zlib pkgs.openssl ];
          shellHook = ''
            export VOGON_DEV_ROOT="$PWD"
            export UV_NO_BUILD_PACKAGE
            UV_NO_BUILD_PACKAGE=$("$UV_PYTHON" -c 'import tomllib; print(" ".join(p["name"] for p in tomllib.load(open("uv.lock", "rb"))["package"] if "registry" in p["source"]))') || exit 1
            if ! vogon-dev-sync; then
              echo "Vogon environment synchronization failed; refusing an incomplete shell." >&2
              exit 1
            fi
            source "$VOGON_DEV_ROOT/.venv/bin/activate"
          '';
        }; });
    };
}
