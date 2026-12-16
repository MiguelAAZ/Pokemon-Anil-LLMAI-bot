#===============================================================================
# Anil AI Bridge - Non-blocking Local TCP JSON-Lines Server
#===============================================================================

begin
  require "socket"
  require "json"
  AnilAIBridge::SOCKET_AVAILABLE = true
rescue LoadError => e
  AnilAIBridge::SOCKET_AVAILABLE = false
  AnilAIBridge.log("Failed to load socket/json: #{e.message}")
end

module AnilAIBridge
  @server = nil
  @client = nil
  @recv_buffer = +""
  @last_bind_attempt_frame = -999

  def self.ensure_server
    return false unless SOCKET_AVAILABLE
    return true if @server && !@server.closed?

    frame = Graphics.respond_to?(:frame_count) ? Graphics.frame_count.to_i : 0
    return false if (frame - @last_bind_attempt_frame) < 180
    @last_bind_attempt_frame = frame

    @server = TCPServer.new(HOST, PORT)
    log("Listening on #{HOST}:#{PORT}")
    true
  rescue Exception => e
    log("TCPServer bind error on #{HOST}:#{PORT}: #{e.class}: #{e.message}")
    @server = nil
    false
  end

  def self.close_client
    if @client
      begin
        @client.close unless @client.closed?
      rescue Exception
        nil
      end
    end
    @client = nil
    @recv_buffer = +""
  end

  def self.accept_pending_client
    return unless @server && !@server.closed?
    readable, = IO.select([@server], nil, nil, 0)
    return unless readable && readable.include?(@server)

    new_sock = @server.accept_nonblock
    close_client if @client
    @client = new_sock
    @client.setsockopt(Socket::IPPROTO_TCP, Socket::TCP_NODELAY, 1) rescue nil
    @recv_buffer = +""
  rescue IO::WaitReadable, Errno::EAGAIN, Errno::EWOULDBLOCK
    nil
  rescue Exception => e
    log("Accept error: #{e.class}: #{e.message}")
  end

  def self.send_json(payload)
    return unless @client && !@client.closed?
    line = JSON.generate(payload) + "\n"
    written = 0
    while written < line.bytesize
      begin
        n = @client.write_nonblock(line.byteslice(written, line.bytesize - written))
        written += n
      rescue IO::WaitWritable, Errno::EAGAIN, Errno::EWOULDBLOCK
        IO.select(nil, [@client], nil, 0.01)
      end
    end
  rescue Errno::EPIPE, Errno::ECONNRESET, IOError
    close_client
  rescue Exception => e
    log("Send error: #{e.class}: #{e.message}")
    close_client
  end

  def self.dispatch_request(req)
    req_id = req["id"]
    cmd = req["cmd"].to_s

    case cmd
    when "ping"
      return {
        "id"   => req_id,
        "ok"   => true,
        "data" => { "pong" => true, "version" => VERSION, "port" => PORT }
      }
    when "get_state"
      return {
        "id"   => req_id,
        "ok"   => true,
        "data" => serialize_state
      }
    when "get_map_grid"
      radius = req["radius"] || 15
      grid = serialize_map_grid(radius)
      if grid.nil?
        return { "id" => req_id, "ok" => false, "error" => "No active map or player" }
      end
      return { "id" => req_id, "ok" => true, "data" => grid }
    when "press_button"
      ok = press_button(req["button"], req["frames"] || 4)
      unless ok
        return { "id" => req_id, "ok" => false, "error" => "Unknown button: #{req['button']}" }
      end
      return { "id" => req_id, "ok" => true, "data" => { "queued" => req["button"] } }
    when "hold_buttons"
      ok = hold_buttons(req["buttons"], req["frames"] || 4)
      unless ok
        return { "id" => req_id, "ok" => false, "error" => "Invalid buttons array" }
      end
      return { "id" => req_id, "ok" => true, "data" => { "queued" => req["buttons"] } }
    when "release_all"
      release_all
      return { "id" => req_id, "ok" => true, "data" => { "released" => true } }
    else
      return { "id" => req_id, "ok" => false, "error" => "Unknown command: #{cmd}" }
    end
  rescue Exception => e
    { "id" => (req ? req["id"] : nil), "ok" => false, "error" => "#{e.class}: #{e.message}" }
  end

  def self.poll_network
    return unless ensure_server
    accept_pending_client
    return unless @client && !@client.closed?

    loop do
      readable, = IO.select([@client], nil, nil, 0)
      break unless readable && readable.include?(@client)

      begin
        chunk = @client.read_nonblock(8192)
        if chunk.nil? || chunk.empty?
          close_client
          return
        end
        @recv_buffer << chunk
      rescue EOFError, Errno::ECONNRESET, Errno::ECONNABORTED, IOError
        close_client
        return
      rescue IO::WaitReadable, Errno::EAGAIN, Errno::EWOULDBLOCK
        break
      end
    end

    while (idx = @recv_buffer.index("\n"))
      line = @recv_buffer.slice!(0, idx + 1).strip
      next if line.empty?
      begin
        req = JSON.parse(line)
        resp = dispatch_request(req)
      rescue JSON::ParserError => e
        resp = { "id" => nil, "ok" => false, "error" => "Invalid JSON: #{e.message}" }
      end
      send_json(resp)
      break unless @client
    end
  end
end
