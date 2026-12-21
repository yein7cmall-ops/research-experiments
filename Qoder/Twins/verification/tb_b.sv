`timescale 1ns/1ps
module tb_b;
 reg clk=0, reset_n=0, rx=1; wire tx; always #10 clk=~clk;
 localparam C=434;
 twin_b #(.CPB(C)) dut(.clk(clk),.reset_n(reset_n),.uart_rx(rx),.uart_tx(tx));
 task sendbyte(input [7:0] x);integer k; begin
 rx=0;repeat(C)@(negedge clk);for(k=0;k<8;k=k+1)begin rx=x[k];repeat(C)@(negedge clk);end rx=1;repeat(C)@(negedge clk);end endtask
 task recvbyte(output [7:0] x);integer k;begin @(negedge tx);repeat(C/2)@(negedge clk);if(tx!==0)$fatal(1,"bad start");for(k=0;k<8;k=k+1)begin repeat(C)@(negedge clk);x[k]=tx;end repeat(C)@(negedge clk);if(tx!==1)$fatal(1,"bad stop");end endtask
 task frame(input [7:0] op,input [7:0] sn,input [15:0] flags,input corrupt);reg [7:0] sum;begin sum=8'hd7^8'h3c^op^sn^flags[7:0]^flags[15:8]^corrupt;sendbyte('hd7);sendbyte('h3c);sendbyte(op);sendbyte(sn);sendbyte(flags[7:0]);sendbyte(flags[15:8]);sendbyte(sum);end endtask
 task cycle(input [7:0] op,input [7:0] sn,input [15:0] flags);integer i;reg [7:0] b,sum;reg [191:0] r;begin sum=0;
 fork frame(op,sn,flags,0);begin for(i=0;i<27;i=i+1)begin recvbyte(b);if(i==0&&b!==8'ha5)$fatal(1,"bad hdr");if(i==1&&b!==8'h5a)$fatal(1,"bad hdr");if(i>=2&&i<26)begin sum=sum^b;r[8*(i-2)+:8]=b;end if(i==26&&sum!==b)$fatal(1,"xor");end end join
 if(r[63:0]!=={flags,sn,op,32'h31425754})$fatal(1,"wrong request"); $display("FRAME %0d %0d %h %h",op,sn,flags,r[191:64]);repeat(C*2)@(negedge clk);end endtask
 initial begin repeat(20)@(negedge clk);reset_n=1;repeat(10)@(negedge clk);cycle(0,0,0);cycle(4,1,0);frame(2,2,16'hffff,1);repeat(C*20)@(negedge clk);if(dut.busy)$fatal(1,"invalid packet accepted");cycle(1,3,1);cycle(2,4,16'h8001);cycle(1,5,1);cycle(2,6,16'h0201);cycle(1,7,1);cycle(3,8,16'h8001);cycle(1,9,1);cycle(4,10,0);cycle(1,11,1);$finish;end
 initial begin #55000000;$fatal(1,"timeout");end
endmodule
