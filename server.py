import socket
import threading

HOST = 'localhost'  # Localhost for testing on one machine
PORT = 5555

clients = []
player_roles = {}  # Maps client socket to role ('W' or 'B')

def handle_client(conn, addr):
    role = player_roles.get(conn)
    print(f"[SERVER] Player assigned role '{role}' connected from {addr}")

    # Send assigned role to client on connection ('W' or 'B')
    try:
        conn.sendall(role.encode('utf-8'))
    except Exception as e:
        print(f"[SERVER] Error sending role to {addr}: {e}")
        return

    while True:
        try:
            data = conn.recv(1024)
            if not data:
                print(f"[SERVER] Player '{role}' disconnected.")
                break

            payload = data.decode('utf-8').strip()
            print(f"[SERVER] Received from '{role}': {payload}")

            # Broadcast move payload to the other player
            for client in clients:
                if client != conn:
                    client.sendall(payload.encode('utf-8'))

        except ConnectionResetError:
            print(f"[SERVER] Player '{role}' forcibly disconnected.")
            break
        except Exception as e:
            print(f"[SERVER] Error handling client '{role}': {e}")
            break

    # Cleanup disconnected client
    if conn in clients:
        clients.remove(conn)
    if conn in player_roles:
        del player_roles[conn]
    conn.close()

def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # Allows immediate reuse of the port after closing
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    server.bind((HOST, PORT))
    server.listen(2)
    print(f"[SERVER] Chess server running on {HOST}:{PORT}. Waiting for 2 players...")

    roles = ['W', 'B']

    while len(clients) < 2:
        conn, addr = server.accept()
        role = roles[len(clients)]
        clients.append(conn)
        player_roles[conn] = role

        # Start a thread to handle incoming messages from this client
        thread = threading.Thread(target=handle_client, args=(conn, addr), daemon=True)
        thread.start()

    print("[SERVER] Both players connected! Match starting...")

    # Keep main thread alive while clients play
    try:
        while True:
            pass
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down server.")
        server.close()

if __name__ == "__main__":
    main()