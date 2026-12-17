#===============================================================================
# Anil AI Bridge - Config & Logger
#===============================================================================

module AnilAIBridge
  HOST     = "127.0.0.1"
  PORT     = (ENV["ANIL_AI_PORT"] || 4567).to_i
  VERSION  = "0.3.0"
  LOG_FILE = "anil_ai_bridge.log"

  def self.log(msg)
    File.open(LOG_FILE, "a", encoding: "UTF-8") do |f|
      f.puts("[#{Time.now.strftime('%H:%M:%S')}] #{msg}")
    end
  rescue Exception
    nil
  end
end
