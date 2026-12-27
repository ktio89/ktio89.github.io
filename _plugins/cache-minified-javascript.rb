require 'uglifier'
require 'uglifier/version'

module CachedJavaScriptMinification
  def compile(source)
    return super unless source.is_a?(String)

    cache = Jekyll::Cache.new('MinifiedJavaScript')
    key = Marshal.dump([Uglifier::VERSION, @options, source])
    cache.getset(key) { super }
  end

  alias_method :compress, :compile
end

Uglifier.prepend(CachedJavaScriptMinification)
